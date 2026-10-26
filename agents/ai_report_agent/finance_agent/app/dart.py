"""OpenDART: 공식 기업코드 ZIP, 목록/원문, 재무계정. 과거 기준일 누출 거절."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import re
from defusedxml import ElementTree
from .schemas import Evidence, Financial, KST
from .settings import DataLimits
from .http_client import ProviderError
from .text import zip_text, plain, normalized_event, disclosure_excerpt
from .earnings import earnings_status

API = 'https://opendart.fss.or.kr/api/'

def amount(value):
    text = str(value or '').replace(',', '').strip()
    if text in ('', '-', 'N/A'):
        return None
    if text.startswith('(') and text.endswith(')'):
        text = '-' + text[1:-1]
    try:
        return Decimal(text)
    except InvalidOperation:
        return None

def publication(day):
    # DART 목록은 접수 날짜만 제공. 정확한 시각으로 가장하지 않는다.
    return datetime.combine(date.fromisoformat(f'{day[:4]}-{day[4:6]}-{day[6:8]}'), time(), KST)

def financial_rows(rows, request, code, year, quarter, basis):
    documents = []
    for metric, ids, names in [
        ('매출액', {'ifrs-full_Revenue'}, {'매출액', '수익(매출액)', '영업수익'}),
        ('영업이익', {'dart_OperatingIncomeLoss'}, {'영업이익', '영업이익(손실)'}),
        ('당기순이익', {'ifrs-full_ProfitLoss'}, {'당기순이익', '당기순이익(손실)', '연결당기순이익'})]:
        matches = [r for r in rows if r.get('sj_div') in ('IS', 'CIS') and
                   (r.get('account_id') in ids or r.get('account_nm', '').replace(' ', '') in names)]
        matches.sort(key=lambda r: (r.get('account_id') not in ids, r.get('sj_div') != 'IS'))
        if not matches:
            continue
        row = matches[0]
        receipt = row.get('rcept_no', '')
        if not re.fullmatch(r'\d{14}', receipt):
            continue
        published = publication(receipt[:8])
        # 현재 API가 미래 정정 버전을 돌려주면 당시 원본으로 가장하지 않는다.
        if published.date() > request.as_of or row.get('currency') != 'KRW':
            continue
        for offset, field in [(0, 'thstrm_amount'), (1, 'frmtrm_amount' if quarter == 4 else 'frmtrm_q_amount')]:
            value = amount(row.get(field))
            if value is None:
                continue
            period = '누적' if quarter == 4 else '분기'
            f = Financial(metric=metric, value=value / Decimal('100000000'), unit='억원',
                          basis=basis, year=year - offset, quarter=quarter, period=period)
            sid = f'DART-{receipt}-{metric}-{year-offset}-Q{quarter}'
            documents.append(Evidence(source_id=sid, company_code=code, kind='financial',
                title=f'{year-offset}년 Q{quarter} {basis} {metric} ({year}년 보고서의 비교계정 포함)',
                url=f'https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}',
                published_at=published, published_precision='date', collected_at=datetime.now(KST),
                coverage='body', event_id=sid, provider='opendart', financial=f,
                content=f'OpenDART 구조화 재무계정. {year-offset}년 Q{quarter} {basis} {period} {metric} {f.value}억원. 원본 필드 {field}; 접수번호 {receipt}; 비교값은 같은 보고서에 공개된 값.'))
    return documents

class DartClient:
    def __init__(self, key, transport, limits=None):
        self.key, self.transport = key, transport
        self.limits = limits or DataLimits.from_env()
        self.companies = None
        self.warnings = []
        self.financial_cache = {}
        self.financial_year = {}
        self.previous_attempted = set()
        self.indicator_periods = {}
        self.indicator_raw = {}

    def json(self, endpoint, **params):
        result = self.transport.json(API + endpoint, {'crtfc_key': self.key, **params})
        status = result.get('status')
        if status == '013':
            return {'list': [], 'total_page': 0}
        if status != '000':
            # 제공자의 메시지도 키를 포함할 수 있으므로 코드만 남긴다.
            raise ProviderError(f'OpenDART 응답 오류 코드 {status}')
        return result

    def identify(self, query):
        if self.companies is None:
            data = self.transport.get(API + 'corpCode.xml', {'crtfc_key': self.key}, ttl=86400)
            xml = zip_text(data, self.limits.zip_bytes)
            try:
                root = ElementTree.fromstring(xml)
            except Exception:
                raise ProviderError('기업코드 XML 형식 오류') from None
            self.companies = [{'name': n.findtext('corp_name'), 'code': n.findtext('stock_code', '').strip(),
                               'corp_code': n.findtext('corp_code')} for n in root.findall('list')
                              if re.fullmatch(r'\d{6}', n.findtext('stock_code', '').strip())]
        matches = [c for c in self.companies if query.strip() in (c['name'], c['code'])]
        if len(matches) != 1:
            raise ValueError('기업명/종목코드가 유일한 상장기업과 일치하지 않습니다')
        return matches[0]

    def listings(self, corp, start, end, category=None):
        rows = []
        for page in range(1, self.limits.pages + 1):
            params = dict(corp_code=corp, bgn_de=start.strftime('%Y%m%d'), end_de=end.strftime('%Y%m%d'),
                          last_reprt_at='N', sort='date', sort_mth='desc', page_count=100, page_no=page)
            if category:
                params['pblntf_ty'] = category
            result = self.json('list.json', **params)
            rows += [r for r in result.get('list', []) if start <= publication(r['rcept_dt']).date() <= end]
            if page >= int(result.get('total_page', 0)):
                break
            if page == self.limits.pages:
                self.warnings.append('DART 목록 페이지 상한: 전체 공시를 확보하지 못했을 수 있음')
        return rows

    def disclosures(self, company, request):
        rows = self.listings(company['corp_code'], request.as_of-timedelta(days=request.disclosure_days-1), request.as_of)
        # 규모/주요사항/실적 순으로 우선하고 선택 범위를 명시한다.
        def priority(row):
            return (0 if earnings_status(row['report_nm']) else 1 if any(w in row['report_nm'] for w in ('사업보고서', '반기보고서', '분기보고서')) else 2 if '주요사항' in row['report_nm'] else 3, -int(row['rcept_dt']))
        rows.sort(key=priority)
        if len(rows) > self.limits.disclosures:
            self.warnings.append(f'주요 공시는 최대 {self.limits.disclosures}건 선택; 전체 공시 목록은 아님')
        result = []
        selected = rows[:self.limits.disclosures]
        periodic = next((r for r in rows if re.search(r'사업보고서|반기보고서|분기보고서',r['report_nm'])),None)
        if self.limits.bodies and periodic and periodic not in selected:
            selected[-1]=periodic
        # 잠정실적 여러 건이 본문 예산을 독점하지 않도록 최신 정기보고서를 먼저 읽는다.
        body_order = sorted(range(len(selected)),key=lambda i:(
            not bool(re.search(r'사업보고서|반기보고서|분기보고서',selected[i]['report_nm'])),i))
        body_indices = set(body_order[:self.limits.bodies])
        for index, row in enumerate(selected):
            receipt = row['rcept_no']
            content, coverage = row['report_nm'], 'title'
            if index in body_indices:
                try:
                    raw = self.transport.get(API + 'document.xml', {'crtfc_key': self.key, 'rcept_no': receipt})
                    content = disclosure_excerpt(zip_text(raw, self.limits.zip_bytes), self.limits.body_chars)
                    if content:
                        coverage = 'body'
                        self.warnings.append(f'{receipt}: 공시 원문 발췌 {len(content)}자; 전체 문서를 읽은 것은 아님')
                except ProviderError:
                    self.warnings.append(f'{receipt}: 원문 확보 실패; 제목만 사용')
            result.append(Evidence(source_id='DART-' + receipt, company_code=company['code'], kind='disclosure',
                title=row['report_nm'], url=f'https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}',
                published_at=publication(row['rcept_dt']), published_precision='date', collected_at=datetime.now(KST),
                coverage=coverage, content=content, event_id=normalized_event(row['report_nm']), provider='opendart',
                earnings_status=earnings_status(row['report_nm'])))
        return result

    def financials(self, company, request, target='latest'):
        cache_key = (company['code'], request.as_of)
        if cache_key not in self.financial_cache:
            # 최신 정기보고서 공개일을 먼저 확인. 현재 연/분기를 추정해 조회하지 않는다.
            rows = self.listings(company['corp_code'], request.as_of-timedelta(days=550), request.as_of, 'A')
            candidates = []
            for row in rows:
                match = re.search(r'(사업보고서|반기보고서|분기보고서).*?\((\d{4})\.(\d{2})\)', row['report_nm'])
                if match and int(match[3]) in (3, 6, 9, 12):
                    candidates.append((int(match[2]), int(match[3])//3, row))
            if not candidates:
                self.financial_cache[cache_key] = []
            else:
                self.indicator_periods[cache_key] = candidates
                year, quarter, _ = max(candidates, key=lambda x: (x[0], x[1], x[2]['rcept_dt']))
                self.financial_year[cache_key] = year
                report_code = {1:'11013', 2:'11012', 3:'11014', 4:'11011'}[quarter]
                result = self.json('fnlttSinglAcntAll.json', corp_code=company['corp_code'],
                                   bsns_year=year, reprt_code=report_code, fs_div='CFS')
                basis = '연결'
                if not result.get('list'):
                    result = self.json('fnlttSinglAcntAll.json', corp_code=company['corp_code'],
                                       bsns_year=year, reprt_code=report_code, fs_div='OFS')
                    basis = '별도'
                data = result.get('list', [])
                self.indicator_raw[(company['code'], request.as_of, year, quarter, basis)] = data
                if any(publication(r['rcept_no'][:8]).date() > request.as_of for r in data if re.fullmatch(r'\d{14}', r.get('rcept_no',''))):
                    self.warnings.append('재무 API가 기준일 이후 정정 자료를 반환: 해당 계정 제외; 당시 원문 복원 필요')
                self.financial_cache[cache_key] = financial_rows(data, request, company['code'], year, quarter, basis)
                for metric in ('매출액','영업이익'):
                    if not any(d.financial.year==year and d.financial.metric==metric for d in self.financial_cache[cache_key]):
                        self.warnings.append(f'최신 보고서 {metric} 부족: 통화/계정/공개일/금액 확인 필요')
        docs = self.financial_cache[cache_key]
        if not docs:
            return []
        year = self.financial_year[cache_key]
        missing_previous = {d.financial.metric for d in docs if d.financial.year==year} - {
            d.financial.metric for d in docs if d.financial.year==year-1}
        if (target == 'previous_year' and missing_previous
                and cache_key not in self.previous_attempted):
            # 비교계정이 비어 있으면 당기 금액을 전년으로 가장하지 않고 전년 보고서를 조회한다.
            self.previous_attempted.add(cache_key)
            quarter, basis = docs[0].financial.quarter, docs[0].financial.basis
            result = self.json('fnlttSinglAcntAll.json', corp_code=company['corp_code'],
                bsns_year=year-1, reprt_code={1:'11013',2:'11012',3:'11014',4:'11011'}[quarter],
                fs_div='CFS' if basis=='연결' else 'OFS')
            prior = [d for d in financial_rows(result.get('list',[]),request,company['code'],year-1,quarter,basis)
                     if d.financial.year==year-1]
            docs += prior
            self.financial_cache[cache_key] = docs
        return [d for d in docs if d.financial.year == year - (target == 'previous_year')]

    def indicators(self, company, request):
        from .indicators import collect_indicators
        return collect_indicators(self, company, request)
