"""긴 텍스트를 임베딩하기 좋은 크기로 자르는 순수 함수 (네트워크/DB 없음)."""
from __future__ import annotations


def chunk_text(text: str, max_chars: int = 220, overlap: int = 50) -> list[str]:
    """max_chars 길이로 overlap만큼 겹치게 자른다.

    overlap을 두는 이유: 문장이 청크 경계에서 잘리면 검색 시 양쪽 청크 다 맥락이 부족해지므로,
    약간 겹쳐서 어느 청크가 매칭돼도 앞뒤 맥락이 조금은 남게 한다.
    """
    if overlap >= max_chars:
        raise ValueError("overlap은 max_chars보다 작아야 합니다")
    text = (text or "").strip()
    if not text:
        return []
    chunks = []
    start = 0
    while start < len(text):
        end = start + max_chars
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = end - overlap
    return chunks
