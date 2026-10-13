import pytest

from pipeline.chunking import chunk_text
from pipeline.embeddings import EMBEDDING_DIM, embed_text, to_pgvector_literal


def test_chunk_text_splits_with_overlap():
    text = "0123456789" * 3  # 30 chars
    chunks = chunk_text(text, max_chars=10, overlap=3)
    assert chunks[0] == "0123456789"
    assert chunks[1][:3] == chunks[0][-3:]  # 겹치는 부분이 실제로 겹친다
    assert "".join(dict.fromkeys("".join(chunks))) != ""  # 뭔가는 나옴


def test_chunk_text_empty_returns_no_chunks():
    assert chunk_text("   ") == []


def test_chunk_text_rejects_overlap_not_smaller_than_max_chars():
    with pytest.raises(ValueError):
        chunk_text("abc", max_chars=10, overlap=10)


def test_embed_text_local_is_deterministic_and_right_dimension():
    v1 = embed_text("삼성전자 사업의 내용")
    v2 = embed_text("삼성전자 사업의 내용")
    v3 = embed_text("다른 텍스트")
    assert len(v1) == EMBEDDING_DIM
    assert v1 == v2
    assert v1 != v3


def test_to_pgvector_literal_format():
    assert to_pgvector_literal([0.1, -0.2, 3.0]) == "[0.1,-0.2,3.0]"
