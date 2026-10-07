"""dart_discover_filings

Phase 0 파일럿 대상 기업들의 DART 공시를 조회해서 Kafka(dart.filings.discovered)로
발행하는 DAG. 아키텍처 문서(claude.ai 프로젝트의 infra-architecture.md) 4장에서
설계한 4개 DAG 중 첫 번째(discover)와 두 번째(backfill) 역할을 겸한다 — Phase 0
단계라 우선 하나로 합쳐두고, 스케일업 시점에 나눌 예정.

트리거 방식:
  - 기본은 schedule=None (수동 트리거). Phase 0에서는 파일럿 기업의 최근 3개년치
    공시를 한 번에 백필하는 용도로 쓴다.
  - params로 bgn_de/end_de(YYYYMMDD)를 넘기면 그 기간만 조회한다. 나중에 운영
    전환 시 schedule="@daily"로 바꾸고 최근 N일만 보도록 좁히면 된다.

다운스트림(다운로드/파싱/임베딩 워커)은 아직 없다 — 이 DAG은 "어떤 공시가
있는지 찾아서 큐에 올리는" 역할까지만 한다.

상태 추적: vector-db(Postgres)의 companies/filings 테이블에 발견한 공시를 기록한다
(pipeline/db/schema.sql, pipeline/db.py). rcept_no가 이미 filings에 있으면 Kafka에
다시 발행하지 않는다 — 수동 트리거 DAG이라 같은 기간으로 여러 번 돌려도(재시도, 실수 등)
중복 이벤트가 쌓이지 않게 하기 위함이다.
"""
from __future__ import annotations

import datetime as dt
import logging

from airflow.decorators import dag, task

from pipeline.config.pilot_companies import PILOT_COMPANIES
from pipeline.dart_client import DartClient
from pipeline.db import get_cursor, upsert_company, upsert_filing_discovered
from pipeline.kafka_producer import get_kafka_producer

logger = logging.getLogger(__name__)

KAFKA_TOPIC = "dart.filings.discovered"

# (pblntf_ty, pblntf_detail_ty): 정기공시 3종 + 감사보고서.
# 코드 출처: DART 개발가이드 공시검색 API (pblntf_ty=A 정기공시, F 외부감사)
REPORT_TYPES = [
    ("A", "A001"),  # 사업보고서
    ("A", "A002"),  # 반기보고서
    ("A", "A003"),  # 분기보고서
    ("F", "F001"),  # 감사보고서
]

DEFAULT_LOOKBACK_DAYS = 365 * 3  # Phase 0 파일럿: 최근 3개년


def _default_date_range() -> tuple[str, str]:
    end = dt.date.today()
    begin = end - dt.timedelta(days=DEFAULT_LOOKBACK_DAYS)
    return begin.strftime("%Y%m%d"), end.strftime("%Y%m%d")


@dag(
    dag_id="dart_discover_filings",
    description="파일럿 기업의 DART 공시를 조회해 Kafka(dart.filings.discovered)로 발행",
    schedule=None,
    start_date=dt.datetime(2026, 1, 1),
    catchup=False,
    tags=["dart", "phase0"],
    params={"bgn_de": None, "end_de": None},
)
def dart_discover_filings():

    @task
    def resolve_pilot_corp_codes() -> list[dict]:
        """pilot_companies.py의 종목코드를 DART corp_code로 변환한다."""
        client = DartClient()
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
            resolved.append(
                {
                    "corp_code": corp.corp_code,
                    "corp_name": corp.corp_name,
                    "stock_code": company["stock_code"],
                    "sector": company.get("sector"),
                }
            )
        logger.info("파일럿 %d개사 중 %d개사 resolve 완료", len(PILOT_COMPANIES), len(resolved))
        if not resolved:
            raise RuntimeError("resolve된 기업이 0개입니다 — DART_API_KEY나 종목코드를 확인하세요")
        return resolved

    @task
    def search_and_publish(companies: list[dict], **context) -> int:
        params = context["params"]
        default_bgn, default_end = _default_date_range()
        bgn_de = params.get("bgn_de") or default_bgn
        end_de = params.get("end_de") or default_end

        client = DartClient()
        producer = get_kafka_producer()

        total_published = 0
        total_skipped = 0
        with get_cursor(commit=True) as cur:
            for company in companies:
                upsert_company(
                    cur,
                    corp_code=company["corp_code"],
                    corp_name=company["corp_name"],
                    stock_code=company["stock_code"],
                    sector=company.get("sector"),
                )
                for pblntf_ty, pblntf_detail_ty in REPORT_TYPES:
                    filings = client.search_filings(
                        corp_code=company["corp_code"],
                        bgn_de=bgn_de,
                        end_de=end_de,
                        pblntf_ty=pblntf_ty,
                        pblntf_detail_ty=pblntf_detail_ty,
                    )
                    for filing in filings:
                        is_new = upsert_filing_discovered(
                            cur,
                            rcept_no=filing.rcept_no,
                            corp_code=filing.corp_code,
                            report_nm=filing.report_nm,
                            rcept_dt=filing.rcept_dt,
                            pblntf_ty=filing.pblntf_ty,
                            pblntf_detail_ty=pblntf_detail_ty,
                        )
                        if not is_new:
                            # 이미 filings 테이블에 있음 = 예전 실행에서 이미 발행한 건.
                            # 같은 기간으로 DAG을 다시 돌려도 Kafka에 중복 발행하지 않는다.
                            total_skipped += 1
                            continue

                        message = {
                            "corp_code": filing.corp_code,
                            "corp_name": filing.corp_name,
                            "stock_code": company["stock_code"],
                            "sector": company.get("sector"),
                            "rcept_no": filing.rcept_no,
                            "report_nm": filing.report_nm,
                            "rcept_dt": filing.rcept_dt,
                            "pblntf_ty": filing.pblntf_ty,
                            "pblntf_detail_ty": pblntf_detail_ty,
                        }
                        producer.send(KAFKA_TOPIC, key=filing.rcept_no, value=message)
                        total_published += 1

        producer.flush()
        logger.info(
            "%s: %d건 신규 발행, %d건 이미 처리되어 스킵 (기간 %s~%s)",
            KAFKA_TOPIC,
            total_published,
            total_skipped,
            bgn_de,
            end_de,
        )
        return total_published

    companies = resolve_pilot_corp_codes()
    search_and_publish(companies)


dart_discover_filings()
