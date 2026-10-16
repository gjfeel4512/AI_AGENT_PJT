"""네이버 뉴스의 식별된 기사 영역만 읽는다. 메뉴/댓글을 본문으로 승격하지 않는다."""
from html.parser import HTMLParser
from datetime import datetime
import re
from urllib.parse import urlparse
from .schemas import KST
from .text import plain


def trusted_article(url):
    parsed = urlparse(url)
    return (parsed.scheme == 'https' and parsed.hostname == 'n.news.naver.com'
            and parsed.port in (None, 443) and not parsed.username and not parsed.password
            and bool(re.fullmatch(r'/(?:mnews/)?article/\d+/\d+', parsed.path)))


class NewsBody(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.parts = []
        self.dates = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'meta' and a.get('property') in ('article:published_time', 'article:modified_time'):
            self.dates.append(a.get('content', ''))
        if a.get('data-date-time'):
            self.dates.append(a['data-date-time'])
        if a.get('id') == 'dic_area':
            self.depth = 1
        elif self.depth and tag not in ('br', 'img', 'hr', 'input', 'meta', 'link', 'source', 'wbr'):
            self.depth += 1
        if self.depth and tag in ('script', 'style'):
            self.skip += 1

    def handle_endtag(self, tag):
        if self.depth:
            if tag in ('script', 'style'):
                self.skip = max(0, self.skip - 1)
            if tag not in ('br', 'img', 'hr', 'input', 'meta', 'link', 'source', 'wbr'):
                self.depth -= 1

    def handle_data(self, data):
        if self.depth and not self.skip:
            self.parts.append(data)


def article_excerpt(raw, source, as_of, max_chars=3500):
    parser = NewsBody()
    parser.feed(raw.decode('utf-8', errors='replace'))
    dates = []
    for value in parser.dates:
        try:
            parsed = datetime.fromisoformat(value)
            dates.append((parsed.replace(tzinfo=KST) if parsed.tzinfo is None else parsed.astimezone(KST)).date())
        except ValueError:
            continue
    # 날짜가 확인되지 않거나 기준일 이후 수정된 원문은 과거 근거로 쓰지 않는다.
    if not dates or min(dates) != source.published_at.astimezone(KST).date() or max(dates) > as_of:
        return None
    content = plain(' '.join(parser.parts))
    return content[:max_chars] if len(content) >= 200 else None
