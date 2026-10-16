"""샘플 도구. 실제 데이터 제공자는 동일한 계약으로 교체한다."""
import json
from datetime import timedelta
from pathlib import Path
from typing import Protocol
from .schemas import Evidence, Request, KST

class DataProvider(Protocol):
    def identify(self, query: str) -> dict: ...
    def fetch(self, kind: str, request: Request, code: str, target: str = 'latest') -> list[Evidence]: ...

class SampleProvider:
    def __init__(self, path: Path | None = None):
        path = path or Path(__file__).resolve().parents[1] / 'data/sample/company.json'
        raw = json.loads(path.read_text(encoding='utf-8'))
        self.companies = raw['companies']
        self.documents = [Evidence.model_validate(d) for d in raw['documents']]

    def identify(self, query):
        matches = [c for c in self.companies if query.strip() in (c['name'], c['code'])]
        if len(matches) != 1:
            raise ValueError('기업을 유일하게 식별할 수 없습니다. 샘플 기업명/코드를 확인하세요')
        return matches[0]

    def fetch(self, kind, request, code, target='latest'):
        docs = [d for d in self.documents if d.company_code == code and d.kind == kind
                and d.published_at.astimezone(KST).date() <= request.as_of]
        if kind != 'financial':
            days = request.news_days if kind == 'news' else request.disclosure_days
            start = request.as_of - timedelta(days=days - 1)
            return [d for d in docs if d.published_at.astimezone(KST).date() >= start]
        if not docs:
            return []
        latest = max(docs, key=lambda d: (d.financial.year, d.financial.quarter,
                                         d.published_at))
        year = latest.financial.year - (target == 'previous_year')
        return [d for d in docs if d.financial.year == year
                and d.financial.quarter == latest.financial.quarter]
