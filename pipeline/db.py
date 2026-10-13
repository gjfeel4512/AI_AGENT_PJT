"""벡터DB(Postgres+pgvector, vector-db 서비스) 연결 헬퍼.

파이프라인 상태 추적(companies/filings)과 앞으로 만들 청크/임베딩 저장에 쓴다.
스키마 정의는 pipeline/db/schema.sql 참고 — 이 파일은 그 스키마를 다루는
파이썬 쪽 함수만 모아둔다.
"""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from typing import Iterator, Optional

import psycopg2
import psycopg2.extensions
import psycopg2.extras


def _creds_from_secrets_manager(secret_arn: str) -> dict:
    """EKS(agent-service)에서는 자격증명을 env var 평문이 아니라 Secrets Manager에서 읽는다
    (IRSA로만 접근 가능, Secrets Store CSI driver는 Fargate 미지원이라 SDK 직접 호출).
    boto3는 로컬 Airflow 워커 이미지엔 안 깔려있어서, 이 경로를 안 쓰면 import조차 안 되게 지연 임포트."""
    import boto3

    client = boto3.client("secretsmanager")
    secret = client.get_secret_value(SecretId=secret_arn)
    return json.loads(secret["SecretString"])


def _connect() -> psycopg2.extensions.connection:
    secret_arn = os.environ.get("VECTOR_DB_SECRET_ARN")
    if secret_arn:
        creds = _creds_from_secrets_manager(secret_arn)
        return psycopg2.connect(
            host=creds["host"], port=int(creds["port"]), dbname=creds["dbname"],
            user=creds["username"], password=creds["password"],
        )
    return psycopg2.connect(
        host=os.environ.get("VECTOR_DB_HOST", "vector-db"),
        port=int(os.environ.get("VECTOR_DB_PORT", "5432")),
        dbname=os.environ["VECTOR_DB_NAME"],
        user=os.environ["VECTOR_DB_USER"],
        password=os.environ["VECTOR_DB_PASSWORD"],
    )


@contextmanager
def get_cursor(commit: bool = False) -> Iterator[psycopg2.extensions.cursor]:
    """with get_cursor(commit=True) as cur: ... 형태로 사용.
    블록이 끝나면(예외 여부와 무관하게) 커넥션을 정리한다.
    commit=True일 때만 커밋하고, 예외가 나면 커밋하지 않은 채로 커넥션이 닫혀서
    자동으로 롤백된다."""
    conn = _connect()
    try:
        cur = conn.cursor()
        yield cur
        if commit:
            conn.commit()
    finally:
        conn.close()


def upsert_company(
    cur: psycopg2.extensions.cursor,
    *,
    corp_code: str,
    corp_name: str,
    stock_code: Optional[str],
    sector: Optional[str],
) -> None:
    cur.execute(
        """
        INSERT INTO companies (corp_code, corp_name, stock_code, sector)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (corp_code) DO UPDATE SET
            corp_name = EXCLUDED.corp_name,
            stock_code = EXCLUDED.stock_code,
            sector = EXCLUDED.sector,
            updated_at = now()
        """,
        (corp_code, corp_name, stock_code, sector),
    )


def upsert_filing_discovered(
    cur: psycopg2.extensions.cursor,
    *,
    rcept_no: str,
    corp_code: str,
    report_nm: str,
    rcept_dt: str,  # "YYYYMMDD" 문자열 그대로 넘기면 SQL에서 DATE로 변환
    pblntf_ty: str,
    pblntf_detail_ty: Optional[str],
) -> bool:
    """새로 발견된 공시를 filings 테이블에 기록한다.

    이미 있는 rcept_no면 아무것도 바꾸지 않고 False를 반환한다 — 호출부(DAG)가
    이 값으로 "Kafka에 새로 발행해야 하는 건인지"를 판단해서, 같은 DAG을 여러 번
    돌려도 중복 발행이 안 생기게 하는 용도다.
    """
    cur.execute(
        """
        INSERT INTO filings (rcept_no, corp_code, report_nm, rcept_dt, pblntf_ty, pblntf_detail_ty)
        VALUES (%s, %s, %s, TO_DATE(%s, 'YYYYMMDD'), %s, %s)
        ON CONFLICT (rcept_no) DO NOTHING
        """,
        (rcept_no, corp_code, report_nm, rcept_dt, pblntf_ty, pblntf_detail_ty),
    )
    return cur.rowcount == 1


# --- 재무 Agent 캐시 (agent_financial_cache) ---------------------------------
# 사업보고서 숫자는 공시되면 바뀌지 않으므로 TTL 없이 영구 캐시로 둔다.

def get_cached_accounts(
    cur: psycopg2.extensions.cursor, *, corp_code: str, bsns_year: int, fs_type: str
) -> Optional[dict]:
    cur.execute(
        "SELECT payload FROM agent_financial_cache WHERE corp_code = %s AND bsns_year = %s AND fs_type = %s",
        (corp_code, bsns_year, fs_type),
    )
    row = cur.fetchone()
    return row[0] if row else None


def set_cached_accounts(
    cur: psycopg2.extensions.cursor, *, corp_code: str, bsns_year: int, fs_type: str, payload: dict
) -> None:
    cur.execute(
        """
        INSERT INTO agent_financial_cache (corp_code, bsns_year, fs_type, payload)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (corp_code, bsns_year, fs_type) DO UPDATE SET
            payload = EXCLUDED.payload,
            cached_at = now()
        """,
        (corp_code, bsns_year, fs_type, psycopg2.extras.Json(payload)),
    )


# --- 문서 청크 임베딩 (document_chunks) -------------------------------------
# content는 파싱 워커가 채운다(아직 없음). 여기서는 content는 있는데 embedding만
# 비어있는 행을 찾아서 채우는, 그 다음 단계만 다룬다.

def get_chunks_missing_embedding(cur: psycopg2.extensions.cursor, *, limit: int = 100) -> list[tuple[int, str]]:
    cur.execute("SELECT id, content FROM document_chunks WHERE embedding IS NULL LIMIT %s", (limit,))
    return cur.fetchall()


def set_chunk_embedding(cur: psycopg2.extensions.cursor, *, chunk_id: int, vector_literal: str) -> None:
    cur.execute("UPDATE document_chunks SET embedding = %s::vector WHERE id = %s", (vector_literal, chunk_id))


def search_similar_chunks(cur: psycopg2.extensions.cursor, *, query_vector_literal: str, top_k: int = 5) -> list[tuple]:
    """코사인 거리(<=>) 기준 가장 가까운 청크 top_k개. (rcept_no, section, content, distance) 반환."""
    cur.execute(
        """
        SELECT rcept_no, section, content, embedding <=> %s::vector AS distance
        FROM document_chunks
        WHERE embedding IS NOT NULL
        ORDER BY distance ASC
        LIMIT %s
        """,
        (query_vector_literal, top_k),
    )
    return cur.fetchall()
