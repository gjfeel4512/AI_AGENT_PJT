"""임베딩 없는 검색. 기업/공개일 필터를 검색 계약에도 유지한다."""
import hashlib
from datetime import timedelta
from typing import Protocol
from .schemas import Evidence, Request, KST

def deduplicate(documents: list[Evidence], collapse_events=True) -> list[Evidence]:
    urls, hashes, events, result = set(), set(), set(), []
    # 본문을 확보한 출처를 요약보다 먼저 선택한다.
    for d in sorted(documents, key=lambda d: ({'body': 0, 'summary': 1, 'title': 2}[d.coverage], -d.published_at.timestamp(), d.source_id)):
        # 한 재무보고서 URL에는 여러 지표/비교기간이 들어 있다.
        if d.financial:
            event = (d.company_code, 'financial', d.source_id)
            if event not in events:
                events.add(event)
                result.append(d)
            continue
        digest = hashlib.sha256(' '.join(d.content.split()).encode()).hexdigest()
        event = (d.company_code, d.kind, d.event_id)
        url_key = (d.company_code, d.kind, str(d.url), d.provider == 'opendart_indicators')
        if url_key in urls or (d.company_code, d.kind, digest) in hashes or (collapse_events and event in events):
            continue
        urls.add(url_key); hashes.add((d.company_code, d.kind, digest)); events.add(event)
        result.append(d)
    return result

class SearchProvider(Protocol):
    def search(self, documents: list[Evidence], query: str, request: Request,
               code: str, max_chars: int) -> list[Evidence]: ...

class LocalSearch:
    def search(self, documents, query, request, code, max_chars):
        eligible = [d for d in documents if d.company_code == code and
                    d.published_at.astimezone(KST).date() <= request.as_of and
                    (d.kind == 'financial' or d.provider == 'opendart_indicators' or d.published_at.astimezone(KST).date() >= request.as_of - timedelta(
                        days=(request.news_days if d.kind == 'news' else request.disclosure_days)-1))]
        terms = query.split()
        phrase = ' '.join(terms)
        eligible.sort(key=lambda d: (
            -int(bool(phrase) and (phrase in ' '.join(d.title.split()) or phrase in ' '.join(d.content.split()))),
            -sum(t in d.content or t in d.title for t in terms), d.source_id))
        result, used = [], 0
        for d in eligible:
            # 전체 근거 JSON 길이를 제한하고 잘린 재무자료는 사용하지 않는다.
            size = len(d.model_dump_json())
            if used + size <= max_chars:
                result.append(d)
                used += size
        return result
