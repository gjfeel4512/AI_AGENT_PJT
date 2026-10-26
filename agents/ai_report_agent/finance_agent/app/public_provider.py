"""키 없는 3종목 통합 테스트: 공식 2025 Q2 보도자료만 조회.

범용 뉴스/DART 대체가 아니다. 날짜/숫자 패턴이 바뀌면 조용히 추정하지 않고 실패한다.
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import re
from .schemas import Evidence, Financial, KST
from .http_client import HttpClient, ProviderError
from .text import plain

SOURCES = {
    '005930': {'name':'삼성전자', 'date':'2025-07-31',
        'url':'https://news.samsung.com/global/samsung-electronics-announces-second-quarter-2025-results',
        'date_marker':'July 31, 2025', 'table':False,
        'patterns': [('매출액', r'Quarterly revenue of KRW ([\d.]+) trillion', 10000),
                     ('영업이익', r'operating profit at KRW ([\d.]+) trillion', 10000)]},
    '000660': {'name':'SK하이닉스', 'date':'2025-07-24',
        'url':'https://news.skhynix.com/en/sk-hynix-announces-2q25-financial-results/',
        'date_marker':'July 24, 2025', 'table':True,
        'patterns': [('매출액', r'Revenues\s+([\d,.]+)\s+[\d,.]+\s+\d+%\s+([\d,.]+)', 10),
                     ('영업이익', r'Operating Profit\s+([\d,.]+)\s+[\d,.]+\s+\d+%\s+([\d,.]+)', 10)]},
    '005380': {'name':'현대차', 'date':'2025-07-24',
        'url':'https://www.hyundai.com/content/hyundai/worldwide/en/newsroom/detail/hyundai-motor-announces-2025-q2-business-results-0000000989.html',
        'date_marker':'July 24, 2025', 'table':True,
        'patterns': [('매출액', r'Revenue\s+([\d,]+)\s+([\d,]+)', 10),
                     ('영업이익', r'Operating Profit\s+([\d,]+)\s+([\d,]+)', 10)]},
}

class PublicProvider:
    def __init__(self, transport=None):
        self.transport = transport or HttpClient()
        self.company = None
        self.documents = None
        self.warnings = ['제한된 공식 실적 발표 URL만 조회: OpenDART/독립 뉴스 전체 수집 검증과 다름',
                         '회사 발표 숫자이며 감사된 재무제표 여부를 별도로 확인해야 함']

    def identify(self, query):
        matches = [(code, info) for code,info in SOURCES.items() if query in (code,info['name'])]
        if len(matches) != 1:
            raise ValueError('public 테스트 지원 종목: 삼성전자/005930, SK하이닉스/000660, 현대차/005380')
        code, info = matches[0]
        self.company = {'code':code, 'name':info['name']}
        if code == '005930':
            self.warnings.append('삼성전자 숫자는 보도자료의 조원 단위 반올림 값 환산; 정밀한 재무제표 수치와 다를 수 있음')
        if code == '000660':
            self.warnings.append('SK하이닉스 페이지 상단 날짜와 본문 발표일이 달라 더 늦은 본문 발표일(2025-07-24)을 사용')
        return self.company

    def load(self):
        if self.documents is not None:
            return
        info = SOURCES[self.company['code']]
        raw = self.transport.get(info['url']).decode('utf-8', errors='replace')
        text = plain(raw)
        if info['date_marker'] not in text:
            raise ProviderError('공식 보도자료 날짜 확인 실패')
        published = datetime.combine(date.fromisoformat(info['date']), time(), KST)
        collected = datetime.now(KST)
        self.documents = []
        for metric, pattern, scale in info['patterns']:
            match = re.search(pattern, text, re.IGNORECASE)
            if match is None:
                raise ProviderError(f'공식 보도자료 {metric} 파싱 실패(임의 수치 생성 없음)')
            for offset, value in enumerate(match.groups()):
                year = 2025-offset
                number = Decimal(value.replace(',', '')) * scale
                sid = f'PUBLIC-{self.company["code"]}-{year}-Q2-{metric}'
                self.documents.append(Evidence(source_id=sid, company_code=self.company['code'], kind='financial',
                    title=f'{self.company["name"]} 2025 Q2 공식 실적 발표: {year} Q2 {metric}',
                    url=info['url'], published_at=published, published_precision='date', collected_at=collected,
                    coverage='body', provider='official_newsroom', event_id=sid,
                    content=f'공식 실적 발표의 숫자만 추출. {year}년 2분기 연결 분기 {metric} {number}억원. 원문 표시 {value}; 원단위 배율 {scale}; 당시 발표 정밀도 그대로 사용.',
                    financial=Financial(metric=metric,value=number,unit='억원',basis='연결',year=year,quarter=2,period='분기')))
        self.documents.append(Evidence(source_id=f'PUBLIC-{self.company["code"]}-NEWS', company_code=self.company['code'],
            kind='news', title=f'{self.company["name"]} 2025년 2분기 공식 실적 발표', url=info['url'],
            published_at=published,published_precision='date',collected_at=collected,coverage='title',
            content='회사 공식 실적 보도자료 제목. 독립 언론 기사 아님; 사업 이슈 본문 요약 미실시.',
            event_id='2025-Q2-earnings',provider='official_newsroom'))

    def fetch(self, kind, request, code, target='latest'):
        if code != self.company['code']:
            raise ValueError('기업 불일치')
        self.load()
        docs = [d for d in self.documents if d.kind==kind and d.published_at.date()<=request.as_of]
        if kind == 'financial':
            year = 2024 if target == 'previous_year' else 2025
            return [d for d in docs if d.financial.year==year]
        days = request.news_days if kind=='news' else request.disclosure_days
        return [d for d in docs if d.published_at.date()>=request.as_of-timedelta(days=days-1)]
