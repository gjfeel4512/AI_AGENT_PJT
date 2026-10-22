"""dart_financial_ratio_batch

docs/Infra architecture.md 4장에서 설계한 4개 DAG 중 세 번째("Agent가 매 질문마다 재계산하지
않고 캐시된 값을 우선 조회") 역할의 Phase 0 구현. 다만 원래 설계는 Silver(MinIO 구조화
재무제표) -> Gold(비율) 배치를 가정했는데, 실제로 구현된 재무 Agent는 MinIO를 거치지
않고 DART 주요계정(fnlttSinglAcnt.json)을 Postgres agent_financial_cache에 바로 캐시하는
구조라(agent/financial/dart_financials.py), 이 DAG도 그 경로를 그대로 따른다 — 비율 자체는
캐시된 원본 계정값으로 Agent가 그때그때 계산해도 충분히 빠르니(순수 나눗셈), 비율까지
미리 구워둘 필요는 없다. 이 DAG이 미리 당겨두는 건 "느리고 비싼 부분"인 DART 호출뿐이다.

파일럿 40개사 x 최대 10개년(fnlttSinglAcnt.json은 한 번 호출에 당기/전기/전전기 3개년이
같이 오므로, bsns_year를 3씩 건너뛰며 호출 - scripts/collect_10yr_history.py와 같은 방식)의
주요계정을 받아 agent_financial_cache에 채워둔다. 재무 Agent는 이 DAG이 안 돌아도(캐시가
비어 있어도) 매 요청 시점에 라이브로 DART를 호출해 캐시를 채우므로, 이 DAG은 필수 의존성이
아니라 "미리 데워두는" 가속용이다 — 사업보고서 숫자는 공시 후 안 바뀌므로 재실행해도
안전(멱등): 이미 캐시된 (corp_code, bsns_year, fs_type)는 그대로 덮어쓰기만 한다.

트리거 방식: dart_discover_filings와 같은 Phase 0 패턴 — schedule=None(수동 트리거).
나중에 사업보고서 시즌(3~4월)에 맞춰 "@yearly"로 바꾸거나 주기적(예: "@weekly")으로
바꿔도 된다 — 기본 경로(full_backfill=False)가 가벼운 변경 감지라 자주 돌려도 괜찮다.

2026-10-14 갱신: "40개사를 매번 전부 다시 긁는" 방식은 전체 상장사로 확장하면 비용이
커진다(fnlttSinglAcnt.json은 비싼 호출). 그래서 기본 동작을 "변경 감지 후 변경된 것만
갱신"으로 바꿨다 — list.json(공시검색, 가벼움)으로 최근 lookback_days일 내 사업보고서/
정정이 새로 올라온 회사만 추려서(select_companies_to_refresh), 그 회사들만 최신
연도를 갱신한다(num_years=1이면 당기/전기/전전기 3개년이 한 번 호출로 갱신됨 - 충분).
params에 full_backfill=true를 주면 예전처럼 전체 회사를 num_years만큼 통째로 다시
긁는다 — 최초 온보딩이나 가끔 하는 전체 재검증용으로만 쓸 것.
"""
from __future__ import annotations

import datetime as dt
import logging

import pendulum
from airflow.decorators import dag, task

from agent.financial.dart_financials import FS_CONSOLIDATED, FinancialClient
from pipeline.config.pilot_companies import PILOT_COMPANIES

logger = logging.getLogger(__name__)

DEFAULT_NUM_YEARS = 10
DEFAULT_LOOKBACK_DAYS = 90  # 사업보고서는 연 1회(3~4월)지만 정정이 비정기적으로 올라오니 여유있게


@dag(
    dag_id="dart_financial_ratio_batch",
    description="파일럿 기업의 DART 주요계정 변경분을 감지해 agent_financial_cache를 갱신함",
    schedule=None,
    start_date=pendulum.datetime(2026, 1, 1, tz="Asia/Seoul"),
    catchup=False,
    tags=["dart", "phase0", "financial"],
    params={"num_years": DEFAULT_NUM_YEARS, "lookback_days": DEFAULT_LOOKBACK_DAYS, "full_backfill": False},
)
def dart_financial_ratio_batch():

    @task
    def resolve_pilot_corp_codes() -> list[dict]:
        """pilot_companies.py의 종목코드를 DART corp_code로 변환한다."""
        client = FinancialClient()
        all_corps = client.fetch_corp_codes()
        by_stock_code = {c.stock_code: c for c in all_corps if c.stock_code}

        resolved = []
        for company in PILOT_COMPANIES:
            corp = by_stock_code.get(company["stock_code"])
            if corp is None:
                logger.warning(
                    "종목코드 %s(%s)를 corpCode.xml에서 찾지 못함 — 건너뜀",
                    company["stock_code"],
                    company["name"],
                )
                continue
            resolved.append({"corp_code": corp.corp_code, "name": company["name"], "stock_code": company["stock_code"]})
        logger.info("파일럿 %d개사 중 %d개사 resolve 완료", len(PILOT_COMPANIES), len(resolved))
        if not resolved:
            raise RuntimeError("resolve된 기업이 0개입니다 — DART_API_KEY나 종목코드를 확인하세요")
        return resolved

    @task
    def select_companies_to_refresh(companies: list[dict], **context) -> list[dict]:
        """변경 감지. full_backfill이면 전체를 그대로 돌려주고, 아니면 최근 lookback_days일
        내 사업보고서/정정이 새로 올라온 회사만 list.json(공시검색)으로 추려낸다(report_nm에
        "사업보고서"가 포함된 것만 - pblntf_detail_ty 필터는 반기/분기보고서까지 같이 섞여 나와서 못 믿음).
        fnlttSinglAcnt.json(주요계정)보다 훨씬 가벼운 API라 전체 기업으로 확장해도 싸다."""
        params = context["params"]
        if params.get("full_backfill"):
            logger.info("full_backfill=True — 변경 감지 생략, %d개사 전체 갱신", len(companies))
            return companies

        lookback_days = params.get("lookback_days") or DEFAULT_LOOKBACK_DAYS
        end_de = dt.date.today().strftime("%Y%m%d")
        bgn_de = (dt.date.today() - dt.timedelta(days=lookback_days)).strftime("%Y%m%d")

        client = FinancialClient()
        changed = []
        for company in companies:
            # pblntf_detail_ty="A001"을 줘도 DART가 반기/분기보고서까지 같이 돌려줘서
            # (2026-10-14 실제 호출로 확인 - 문서상 사업보고서 전용 코드인데 실제로는 안 걸러짐)
            # report_nm으로 직접 "사업보고서"만 추려낸다. fnlttSinglAcnt.json(주요계정)은
            # reprt_code=11011(사업보고서)만 쓰므로 반기/분기보고서 변경은 캐시에 영향이 없다.
            filings = [
                f for f in client.search_filings(corp_code=company["corp_code"], bgn_de=bgn_de, end_de=end_de, pblntf_ty="A")
                if "사업보고서" in f.report_nm
            ]
            if filings:
                changed.append(company)
                logger.info("%s(%s): 최근 %d일 내 사업보고서 %d건 발견", company["name"], company["stock_code"], lookback_days, len(filings))
        logger.info("변경 감지: %d개사 중 %d개사 갱신 대상", len(companies), len(changed))
        return changed

    @task
    def backfill_financial_cache(companies: list[dict], **context) -> int:
        params = context["params"]
        # 증분 갱신(변경 감지로 추려진 회사)은 최신 연도 1개만 요청해도 fetch_key_accounts_range가
        # 한 번 호출로 당기/전기/전전기 3개년을 같이 채워준다 - 굳이 N개년을 전부 다시 긁을 필요 없음.
        num_years = (params.get("num_years") or DEFAULT_NUM_YEARS) if params.get("full_backfill") else 1
        latest_year = dt.date.today().year - 1  # 올해 사업보고서는 아직 안 나왔을 가능성이 높음

        client = FinancialClient()
        total_years_cached = 0
        for company in companies:
            years = client.fetch_key_accounts_range(company["corp_code"], latest_year, num_years, FS_CONSOLIDATED)
            total_years_cached += len(years)
            logger.info("%s(%s): %d/%d개년 캐시 완료", company["name"], company["stock_code"], len(years), num_years)

        logger.info("%d개사, 총 %d개 연도 캐시 완료", len(companies), total_years_cached)
        return total_years_cached

    companies = resolve_pilot_corp_codes()
    to_refresh = select_companies_to_refresh(companies)
    backfill_financial_cache(to_refresh)


dart_financial_ratio_batch()
