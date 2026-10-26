"""HTML/XML을 실행하지 않고 텍스트로 읽는다."""
import html
from html.parser import HTMLParser
import io
import re
import zipfile
from .http_client import ProviderError

class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip += 1
    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.skip = max(0, self.skip - 1)
    def handle_data(self, text):
        if not self.skip:
            self.parts.append(text)

def plain(text):
    parser = PlainText()
    parser.feed(text)
    return ' '.join(html.unescape(' '.join(parser.parts)).split())

def zip_text(data, max_bytes):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files = [i for i in archive.infolist() if i.filename.lower().endswith(('.xml', '.html', '.htm'))]
            if sum(i.file_size for i in files) > max_bytes or len(files) > 100:
                raise ProviderError('압축 원문 크기/파일 수 상한 초과')
            return '\n'.join(archive.read(i).decode('utf-8', errors='replace') for i in files)
    except zipfile.BadZipFile:
        raise ProviderError('공시/기업코드 압축 응답 형식 오류') from None

def normalized_event(title):
    cleaned = re.sub(r'\[(?:기재정정|첨부정정)\]|[^\w가-힣]', '', title).lower()
    return cleaned


def disclosure_excerpt(raw, max_chars):
    """공시의 첫 페이지만 자르지 않고 사업/투자/위험 본문을 나누어 발췌한다.

    단어 주변 원문 구절만 반환하며 요약이나 새로운 사실을 만들지 않는다.
    표/문단 경계를 남기고 목차의 짧은 항목은 제외한다.
    """
    raw = re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>', '', raw, flags=re.I | re.S)
    raw = re.sub(r'</?(?:P|TR|TITLE|SUBTITLE|SECTION[^\s>]*|DIV|BR)\b[^>]*>', '\n', raw, flags=re.I)
    lines = [plain(line) for line in raw.splitlines()]
    lines = [line for line in lines if line]
    text = '\n'.join(lines)
    if len(text) <= max_chars:
        return text
    groups = [
        ('사업구조', ('사업의 개요', '주요 사업의 내용', '주요사업의 내용')),
        ('사업·제품·수요', ('사업의 개요', '사업의 내용', '영업개황', '주요 제품', '주요제품', 'HBM', '수요', '경쟁')),
        ('매출·생산·투자', ('매출 및', '생산능력', '시설투자', '설비투자', '투자계획', '수주상황')),
        ('위험·민감도', ('위험관리', '시장위험', '가격위험', '신용위험', '환위험', '유동성위험', '불확실', '위험요인')),
        ('현금·재무', ('현금흐름', '차입금', '재고자산', '자금조달')),
    ]
    chunks, spans = [], []
    # 맨 앞은 접수 표지/목차일 수 있다. 본문 후보는 뒤쪽에서 찾는다.
    allowance = max(100, (max_chars - 180) // len(groups))
    for label, words in groups:
        options = []
        position = 0
        for index, line in enumerate(lines):
            matches = sum(word in line for word in words)
            window = '\n'.join(lines[index:index+12])
            if matches and len(window) > 160 and not re.search(r'\.{3,}|목\s*차', line):
                # 실질적인 서술이 있는 문단을 목차/숫자 표보다 우선한다.
                prose = sum(x in window for x in ('합니다', '있습니다', '당사', '수요', '변동', '생산', '경쟁'))
                if not any(start <= position < end for start, end in spans):
                    specific = sum(word in line for word in words if word not in ('수요', '경쟁', '불확실', '차입금'))
                    options.append((specific*3+prose, matches, len(line) > 80, -position, position))
            position += len(line) + 1
        if options:
            start = max(options)[-1]
            stop = min(len(text), start + allowance)
            spans.append((start, stop))
            chunks.append(f'[{label}: 원문 발췌]\n' + text[start:stop])
    if not chunks:
        return text[:max_chars]
    # 선택 구절 사이 생략을 명시해 문단이 연속된 원문으로 오인되지 않게 한다.
    return '\n\n[중간 생략]\n\n'.join(chunks)[:max_chars]
