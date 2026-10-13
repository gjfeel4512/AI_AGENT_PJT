from unittest.mock import MagicMock, patch

from agent.financial.tools import vector_search
from pipeline.embed_chunks import embed_pending_chunks


def test_embed_pending_chunks_embeds_each_pending_row():
    with patch("pipeline.embed_chunks.get_cursor") as mock_get_cursor, \
         patch("pipeline.embed_chunks.get_chunks_missing_embedding", return_value=[(1, "내용1"), (2, "내용2")]), \
         patch("pipeline.embed_chunks.set_chunk_embedding") as mock_set:
        mock_get_cursor.return_value.__enter__.return_value = MagicMock()
        n = embed_pending_chunks(batch_size=10)

    assert n == 2
    assert mock_set.call_count == 2
    first_call = mock_set.call_args_list[0]
    assert first_call.kwargs["chunk_id"] == 1
    assert first_call.kwargs["vector_literal"].startswith("[") and first_call.kwargs["vector_literal"].endswith("]")


def test_vector_search_returns_hits_sorted_by_distance():
    rows = [("20260101000001", "사업의 내용", "요약 내용", 0.12)]
    with patch("pipeline.db.get_cursor"), patch("pipeline.db.search_similar_chunks", return_value=rows):
        result = vector_search("테스트 질문", top_k=3)

    assert result["query"] == "테스트 질문"
    assert result["hits"][0]["content"] == "요약 내용"
    assert result["hits"][0]["distance"] == 0.12
    assert result["hits"][0]["source"]["rcept_no"] == "20260101000001"


def test_vector_search_returns_empty_note_when_no_chunks_indexed():
    with patch("pipeline.db.get_cursor"), patch("pipeline.db.search_similar_chunks", return_value=[]):
        result = vector_search("테스트 질문")
    assert result["hits"] == []
    assert "note" in result


def test_vector_search_degrades_gracefully_when_db_unavailable():
    with patch("pipeline.db.get_cursor", side_effect=RuntimeError("DB 연결 실패")):
        result = vector_search("테스트 질문")
    assert result["hits"] == []
    assert "note" in result
