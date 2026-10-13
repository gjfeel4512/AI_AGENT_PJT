"""document_chunks에서 embedding이 비어있는 행을 찾아 채우는 워커.

파싱 워커(아직 없음 - 공시 원문 다운로드/텍스트 추출)가 content를 채운 뒤에 돌리는
다음 단계만 담당한다. content가 비어있으면(행 자체가 없으면) 할 일이 없는 게 정상.
사용법: python -m pipeline.embed_chunks
"""
from __future__ import annotations

import logging

from pipeline.db import get_chunks_missing_embedding, get_cursor, set_chunk_embedding
from pipeline.embeddings import embed_text, to_pgvector_literal

logger = logging.getLogger(__name__)


def embed_pending_chunks(batch_size: int = 100) -> int:
    """embedding이 NULL인 행을 최대 batch_size개 채우고, 처리한 행 수를 돌려준다."""
    with get_cursor(commit=True) as cur:
        rows = get_chunks_missing_embedding(cur, limit=batch_size)
        for chunk_id, content in rows:
            vector = embed_text(content)
            set_chunk_embedding(cur, chunk_id=chunk_id, vector_literal=to_pgvector_literal(vector))
    return len(rows)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    n = embed_pending_chunks()
    logger.info("%d개 청크에 임베딩을 채웠습니다.", n)
