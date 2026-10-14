"""dart_financial_ratio_batch

Infra architecture.md 4장에서 설계한 4개 DAG 중 세 번째("Agent가 매 질문마다 재계산하지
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
나중에 사업보고서 시즌(3~4월)에 맞춰 "@yearly"로 바꾸거나, dart_discover_filings가
사업보고서 정정을 발견했을 때 트리거되도록 바꾸면 된다.
"""
from __future__ import annotations

import datetime as dt
import logging

from airflow.decorators import dag, task

from agent.financial.dart_financials import FS_CONSOLIDATED, FinancialClient
from pipeline.config.pilot_companies import PILOT_COMPANIES

logger = logging.getLogger(__name__)

DEFAULT_NUM_YEARS = 10


@dag(
    dag_id="dart_financial_ratio_batch",
    description="파일럿 기업의 DART 주요계정을 N개년치 미리 당겨 agent_financial_cache를 채움",
    schedule=None,
    start_date=dt.datetime(2026, 1, 1),
    catchup=False,
    tags=["dart", "phase0", "financial"],
    params={"num_years": DEFAULT_NUM_YEARS},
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
    def backfill_financial_cache(companies: list[dict], **context) -> int:
        num_years = context["params"].get("num_years") or DEFAULT_NUM_YEARS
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
    backfill_financial_cache(companies)


dart_financial_ratio_batch()
