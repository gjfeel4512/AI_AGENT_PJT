"""공식 실적 발표를 찾아 정기보고서 재무계정과 구분해 보존한다."""
import hashlib
import json
import re
from datetime import datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

from .schemas import Evidence, KST
from .text import plain, normalized_event

SAMSUNG_NEWSROOM = 'https://news.samsung.com/kr/'


def earnings_status(title):
    compact = re.sub(r'\s+', '', title)
    if '실적' not in compact:
        return None
    if '잠정' in compact:
        return 'preliminary'
    if '실적발표' in compact or '영업실적' in compact:
        return 'announced'
    return None


class ReleasePage(HTMLParser):
    """링크와 JSON-LD 데이터만 읽는다. 스크립트는 실행하지 않는다."""
    def __init__(self):
        super().__init__()
        self.links, self.articles = [], []
        self.anchor = None
        self.schema = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a':
            self.anchor = [attrs.get('href', ''), []]
        if tag == 'script' and attrs.get('type') == 'application/ld+json':
            self.schema = []

    def handle_data(self, text):
        if self.anchor is not None:
            self.anchor[1].append(text)
        if self.schema is not None:
            self.schema.append(text)

    def handle_endtag(self, tag):
        if tag == 'a' and self.anchor is not None:
            self.links.append((self.anchor[0], ' '.join(' '.join(self.anchor[1]).split())))
            self.anchor = None
        if tag == 'script' and self.schema is not None:
            try:
                self._articles(json.loads(''.join(self.schema)))
            except (ValueError, TypeError):
                pass
            self.schema = None

    def _articles(self, value):
        if isinstance(value, list):
            for item in value:
                self._articles(item)
        elif isinstance(value, dict):
            kinds = value.get('@type', [])
            if 'NewsArticle' in ([kinds] if isinstance(kinds, str) else kinds):
                self.articles.append(value)
            self._articles(value.get('@graph', []))


class OfficialEarnings:
    def __init__(self, transport):
        self.transport = transport
        self.warnings = []

    def fetch(self, company, request):
        if company['code'] != '005930':
            return []
        # 고정 분기 URL이나 저장 수치를 사용하지 않고 매 요청마다 최신 목록을 읽는다.
        page = ReleasePage()
        page.feed(self.transport.get(SAMSUNG_NEWSROOM, ttl=0).decode('utf-8'))
        links = []
        for href, title in page.links:
            url = urljoin(SAMSUNG_NEWSROOM, href)
            parsed = urlparse(url)
            if parsed.scheme != 'https' or parsed.netloc != 'news.samsung.com' or not parsed.path.startswith('/kr/'):
                continue
            if re.search(r'삼성전자.*\d{4}년\s*[1-4]분기\s*(?:잠정\s*)?실적\s*발표', title) and url not in links:
                links.append(url)
        result = []
        start = request.as_of - timedelta(days=request.disclosure_days - 1)
        for url in links[:2]:
            try:
                article_page = ReleasePage()
                article_page.feed(self.transport.get(url, ttl=0).decode('utf-8'))
                article = next((a for a in article_page.articles
                    if '삼성전자' in a.get('headline', '') and earnings_status(a.get('headline', ''))), None)
                if article is None:
                    raise ValueError('공식 발표 본문 구조 변경')
                published = datetime.fromisoformat(article['datePublished'].replace('Z', '+00:00'))
                if published.tzinfo is None:
                    raise ValueError('공개 시각의 시간대 없음')
                if not start <= published.astimezone(KST).date() <= request.as_of:
                    continue
                if article.get('dateModified'):
                    modified = datetime.fromisoformat(article['dateModified'].replace('Z', '+00:00'))
                    if modified.tzinfo is None:
                        raise ValueError('수정 시각의 시간대 없음')
                    if modified.astimezone(KST).date() > request.as_of:
                        self.warnings.append('공식 발표의 현재 수정본이 기준일 이후 자료여서 제외함; 과거 원문 복원 필요')
                        continue
                body = plain(article.get('articleBody', ''))
                if not body:
                    raise ValueError('공식 발표 본문 없음')
                title = article['headline']
                sid = 'IR-' + hashlib.sha256(url.encode()).hexdigest()[:16]
                result.append(Evidence(source_id=sid, company_code=company['code'], kind='disclosure',
                    title=title, url=url, published_at=published, collected_at=datetime.now(KST),
                    coverage='body', content=body[:self.transport.limits.body_chars],
                    event_id=normalized_event(title), provider='samsung_newsroom',
                    earnings_status=earnings_status(title)))
            except (OSError, ValueError, KeyError, TypeError):
                self.warnings.append('삼성전자 공식 실적 발표 원문 확보 실패: 최신 발표를 확인하지 못했을 수 있음')
        if not result:
            self.warnings.append('삼성전자 공식 뉴스룸 최신 목록에서 기준일·공시 기간 안의 실적 발표를 확보하지 못함; 과거 전체 발표 검색은 아님')
        return sorted(result, key=lambda d: d.published_at, reverse=True)
