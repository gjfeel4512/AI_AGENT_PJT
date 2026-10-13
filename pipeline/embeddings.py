"""임베딩 벡터 생성. EMBEDDING_PROVIDER(기본 local)로 공급자를 바꾼다.
document_chunks.embedding이 vector(1536)이라 두 공급자 다 1536차원을 돌려준다.
임베딩 워커(pipeline)와 vector_search 도구(agent) 양쪽에서 이 모듈 하나만 쓴다.
"""
from __future__ import annotations

import hashlib
import json
import os

EMBEDDING_DIM = 1536


def _local_embed(text: str) -> list[float]:
    """해시 기반 결정론적 가짜 임베딩 - 의미 유사도는 없지만 무료/오프라인으로
    청킹->저장->검색 배선 전체를 테스트하는 용도. ponytail: 실제 의미 기반 검색이
    필요하면 EMBEDDING_PROVIDER=bedrock로 전환."""
    vec: list[float] = []
    counter = 0
    while len(vec) < EMBEDDING_DIM:
        digest = hashlib.sha256(f"{text}:{counter}".encode("utf-8")).digest()
        vec.extend(b / 255.0 - 0.5 for b in digest)
        counter += 1
    return vec[:EMBEDDING_DIM]


def _bedrock_embed(text: str) -> list[float]:
    import boto3  # 로컬 provider만 쓰면 boto3 없이도 동작하게 지연 임포트

    region = os.environ.get("BEDROCK_REGION", "us-west-1")
    model_id = os.environ.get("BEDROCK_EMBEDDING_MODEL_ID", "amazon.titan-embed-text-v1")  # v1=1536차원 (스키마와 일치)
    client = boto3.client("bedrock-runtime", region_name=region)
    resp = client.invoke_model(modelId=model_id, body=json.dumps({"inputText": text}))
    return json.loads(resp["body"].read())["embedding"]


def embed_text(text: str) -> list[float]:
    provider = os.environ.get("EMBEDDING_PROVIDER", "local")
    if provider == "bedrock":
        return _bedrock_embed(text)
    return _local_embed(text)


def to_pgvector_literal(vector: list[float]) -> str:
    """psycopg2로 vector(N) 컬럼에 넣을 때 쓰는 pgvector 입력 리터럴 ('[0.1,0.2,...]')."""
    return "[" + ",".join(str(v) for v in vector) + "]"
