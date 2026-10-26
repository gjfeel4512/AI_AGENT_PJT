"""네이버 공식 뉴스 검색 API. 본문 수집을 가장하지 않는다."""
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
import hashlib
from .schemas import Evidence, KST
from .text import plain, normalized_event
from .settings import DataLimits

class NaverNews:
    def __init__(self, client_id, secret, transport, limits=None):
        self.headers = {'X-Naver-Client-Id': client_id, 'X-Naver-Client-Secret': secret}
        self.transport = transport
        self.limits = limits or DataLimits.from_env()
        self.warnings = []
        self.article_links = {}

    def fetch(self, company, request, query=None):
        start = request.as_of - timedelta(days=request.news_days - 1)
        result = []
        seen_urls = set()
        for page in range(self.limits.pages):
            if getattr(self.transport, 'calls', 0) >= getattr(self.transport, 'limits', self.limits).http_calls:
                self.warnings.append('외부 조회 한도 도달: 추가 뉴스 검색 중단; 확보한 자료로 분석 계속')
                break
            raw = self.transport.json('https://openapi.naver.com/v1/search/news.json',
                {'query': company['name'] + (' '+query if query else ''), 'display':100, 'start':page*100+1, 'sort':'date'}, self.headers)
            items = raw.get('items', [])
            oldest = None
            for item in items:
                published = parsedate_to_datetime(item['pubDate']).astimezone(KST)
                oldest = published.date() if oldest is None else min(oldest, published.date())
                title, content = plain(item['title']), plain(item.get('description', ''))
                if not start <= published.date() <= request.as_of:
                    continue
                if company['name'].lower().replace(' ', '') not in (title + content).lower().replace(' ', ''):
                    continue
                url = item.get('originallink') or item['link']
                if url in seen_urls:
                    continue
                seen_urls.add(url)
                sid = 'NEWS-' + hashlib.sha256(url.encode()).hexdigest()[:16]
                self.article_links[sid] = item.get('link', '')
                result.append(Evidence(source_id=sid, company_code=company['code'], kind='news',
                    title=title, url=url, published_at=published, collected_at=datetime.now(KST),
                    event_date=None, coverage='summary' if content else 'title', provider='naver',
                    content=content or title, event_id=normalized_event(title)))
            # 페이지 전체 후보를 확인한 뒤 기업명이 제목에 있는 자료를
            # 우선한다. 요약에만 언급된 시장 기사가 한도를 먼저 채우지 않도록 한다.
            name = company['name'].lower().replace(' ', '')
            direct = sum(name in d.title.lower().replace(' ', '') for d in result)
            if direct >= self.limits.news:
                break
            if not items or oldest is not None and oldest < start:
                break
            if page == self.limits.pages - 1:
                self.warnings.append('뉴스 페이지 상한: 과거 기준일 자료의 검색 범위가 불완전할 수 있음')
        name = company['name'].lower().replace(' ', '')
        result.sort(key=lambda d:(name not in d.title.lower().replace(' ', ''), -d.published_at.timestamp(),d.source_id))
        selected = result[:self.limits.news]
        if len(result) >= self.limits.news:
            self.warnings.append(f'뉴스 최대 {self.limits.news}건 선택; 전체 기간 기사 확보를 보장하지 않음')
        indirect = sum(name not in d.title.lower().replace(' ', '') for d in selected)
        if indirect:
            self.warnings.append(f'뉴스 {indirect}건은 기업명이 검색 요약에만 등장함; 회사 고유 이슈 관련성 추가 확인 필요')
        return selected

    def enrich(self, documents, request):
        from .news_body import trusted_article, article_excerpt
        from .http_client import ProviderError
        result, attempted = [], 0
        for source in documents:
            url = self.article_links.get(source.source_id, '')
            remaining = getattr(self.transport, 'limits', self.limits).http_calls - getattr(self.transport, 'calls', 0)
            if attempted < 3 and trusted_article(url) and remaining > 0:
                attempted += 1
                try:
                    raw = self.transport.get(url, allow_redirects=False)
                    body = article_excerpt(raw, source, request.as_of)
                    if body:
                        source = source.model_copy(update={'content':body, 'coverage':'body'})
                        self.warnings.append(f'{source.source_id}: 네이버 제공 기사 본문 {len(body)}자 발췌; 전체 기사 확보 아님')
                    else:
                        self.warnings.append(f'{source.source_id}: 본문 영역/날짜 확인 불가; 검색 요약만 사용')
                except (ProviderError, ValueError):
                    self.warnings.append(f'{source.source_id}: 기사 본문 확보 실패; 검색 요약만 사용')
            if remaining <= 0:
                self.warnings.append('외부 조회 한도 도달: 기사 본문 추가 수집 중단; 확보한 본문·검색 요약 사용')
            result.append(source)
        return result
