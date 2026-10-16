"""추가 LLM 없이 제한된 재무 조회와 Decimal 계산. 미확인을 미공개로 단정하지 않는다."""
from decimal import Decimal
import json
import re
from .schemas import Indicator, Evidence, KST
from .dart import amount, publication
from .http_client import ProviderError
from .harness import LimitExceeded
from datetime import datetime

RULES = {
    '매출액': ('IS', {'ifrs-full_Revenue'}, {'매출액', '수익(매출액)', '영업수익'}),
    '영업이익': ('IS', {'dart_OperatingIncomeLoss'}, {'영업이익', '영업이익(손실)'}),
    '영업현금흐름': ('CF', {'ifrs-full_CashFlowsFromUsedInOperatingActivities'}, {'영업활동현금흐름', '영업활동으로인한현금흐름'}),
    '유형자산 취득 현금지출': ('CF', {'ifrs-full_PurchaseOfPropertyPlantAndEquipment', 'ifrs-full_PaymentsToAcquirePropertyPlantAndEquipment'}, {'유형자산의취득', '유형자산취득'}),
    '감가상각비': ('CF', {'ifrs-full_Depreciation', 'dart_DepreciationExpense'}, {'감가상각비', '유형자산감가상각비'}),
    '이자비용': ('IS', {'ifrs-full_InterestExpense', 'dart_InterestExpenses'}, {'이자비용'}),
    '단기차입금': ('BS', {'ifrs-full_ShorttermBorrowings'}, {'단기차입금'}),
    '유동성장기차입금': ('BS', {'dart_CurrentPortionOfLongTermBorrowings'}, {'유동성장기차입금'}),
    '장기차입금': ('BS', {'dart_LongTermBorrowingsGross', 'ifrs-full_LongtermBorrowings'}, {'장기차입금'}),
}
BORROWINGS = ('단기차입금', '유동성장기차입금', '장기차입금')
LIMITATION = ('금액은 누적 손익·현금흐름 또는 기말 잔액입니다. 서로 다른 누적 기간을 전분기 성장률로 비교하지 않습니다. '
              '유형자산 취득 지출은 공시상 투자 계획·전체 설비투자와 다를 수 있고, 차입금 합계는 사채·리스부채를 포함하지 않습니다.')


def snapshot(rows, request, code, year, quarter, basis):
    """당기 값만 읽는다. 보고서의 전기말 잔액을 전년 동기 값으로 오인하지 않는다."""
    items, receipts = [], set()
    for metric, (statement, ids, names) in RULES.items():
        matches = [r for r in rows if r.get('sj_div') in ((statement, 'CIS') if statement == 'IS' else (statement,))
                   and (r.get('account_id') in ids or re.sub(r'\s+', '', r.get('account_nm', '')) in names)]
        # 표준 ID가 있으면 이름 기반 후보를 함께 합산하지 않는다.
        standard = [r for r in matches if r.get('account_id') in ids]
        matches = standard or matches
        if statement == 'IS' and any(r.get('sj_div') == 'IS' for r in matches):
            matches = [r for r in matches if r.get('sj_div') == 'IS']
        values, invalid = [], []
        for row in matches:
            receipt = row.get('rcept_no', '')
            if not re.fullmatch(r'\d{14}', receipt) or publication(receipt[:8]).date() > request.as_of:
                invalid.append('접수번호 오류 또는 기준일 이후 정정 자료')
                continue
            if row.get('currency') != 'KRW':
                invalid.append('원화 계정 아님')
                continue
            if row.get('bsns_year') and str(row['bsns_year']) != str(year):
                invalid.append('사업연도 불일치')
                continue
            if row.get('reprt_code') and row['reprt_code'] != {1:'11013',2:'11012',3:'11014',4:'11011'}[quarter]:
                invalid.append('보고서 기간 불일치')
                continue
            expected = 'CFS' if basis == '연결' else 'OFS'
            if row.get('fs_div') and row['fs_div'] != expected:
                invalid.append('연결·별도 불일치')
                continue
            field = 'thstrm_add_amount' if statement == 'IS' and quarter in (2, 3) else 'thstrm_amount'
            value = amount(row.get(field))
            if value is None or not value.is_finite():
                invalid.append('누적 금액 또는 당기 금액 없음')
                continue
            values.append((value / Decimal('100000000'), receipt, field))
        unique = {(v, r) for v, r, _ in values}
        item = Indicator(metric=metric, year=year, quarter=quarter, basis=basis,
                         period='기말' if statement == 'BS' else '누적', status='unavailable',
                         note='정확한 구조화 계정 미확보; 미공개 여부는 판단하지 않음')
        if len(unique) == 1 and not invalid:
            value, receipt, field = values[0]
            sid = f'DART-IND-{receipt}-{year}-Q{quarter}-{basis}'
            item = item.model_copy(update={'value': value, 'status': 'confirmed', 'source_ids': [sid],
                         'note': f'OpenDART {statement}/{field}; 원화→억원 변환. '+
                         ('현금흐름표 지출 계정 원래 부호 유지; 전체 설비투자와 동일하지 않음' if metric == '유형자산 취득 현금지출' else '')})
            receipts.add(receipt)
        elif invalid or len(unique) > 1:
            item.note = '; '.join(dict.fromkeys(invalid)) if invalid else '복수 계정 값·접수번호가 달라 자동 선택하지 않음'
        items.append(item)
    by_metric = {x.metric: x for x in items}
    revenue, profit = by_metric['매출액'], by_metric['영업이익']
    margin = Indicator(metric='영업이익률', unit='%', year=year, quarter=quarter, basis=basis,
                       period='누적', status='not_comparable', note='같은 보고서 누적 매출·영업이익이 필요하며 매출 0이면 계산 불가')
    if revenue.status == profit.status == 'confirmed' and revenue.value != 0 and revenue.source_ids == profit.source_ids:
        margin = margin.model_copy(update={'status':'confirmed', 'value':(profit.value/revenue.value*100).quantize(Decimal('0.01')),
                      'source_ids': revenue.source_ids, 'note':'Python 계산: 같은 기간·기준 영업이익 / 매출액 × 100'})
    items.append(margin)
    parts = [by_metric[k] for k in BORROWINGS]
    loans = Indicator(metric='차입금 합계(사채·리스 제외)', year=year, quarter=quarter, basis=basis, period='기말',
                      status='unavailable', note='단기·유동성장기·장기차입금 3개 계정 모두 필요. 누락을 0으로 가정하지 않음')
    if all(p.status == 'confirmed' for p in parts) and len({tuple(p.source_ids) for p in parts}) == 1:
        loans = loans.model_copy(update={'value':sum((p.value for p in parts),Decimal(0)), 'status':'confirmed',
                       'source_ids':parts[0].source_ids, 'note':'Python 합산: 단기+유동성장기+장기차입금. 사채·리스부채 제외'})
    items.append(loans)
    documents = []
    for receipt in receipts:
        sid = f'DART-IND-{receipt}-{year}-Q{quarter}-{basis}'
        payload = '\n'.join(f'{i.metric}: {i.value}{i.unit} ({year}년 Q{quarter}, {basis}, {i.period})'
                            for i in items if sid in i.source_ids)
        documents.append(Evidence(source_id=sid, company_code=code, kind='disclosure',
            title=f'구조화 재무지표 {year} Q{quarter} {basis}',
            url=f'https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}', published_at=publication(receipt[:8]),
            collected_at=datetime.now(KST), coverage='body', event_id=sid, provider='opendart_indicators',
            content=LIMITATION+'\n'+payload))
    return items, documents


def compare_indicators(items):
    for item in items:
        item.comparison_note = '동일 분기·누적기간·단위·연결/별도 전년 자료 미확보; 전분기 증감률 계산하지 않음'
        if item.status != 'confirmed':
            continue
        previous = next((p for p in items if p.status == 'confirmed' and p.metric == item.metric
                         and p.year == item.year-1 and (p.quarter,p.period,p.basis,p.unit)==
                         (item.quarter,item.period,item.basis,item.unit)), None)
        if previous is not None:
            if item.unit == '%':
                item.comparison_note = f'전년 동기 대비 {item.value-previous.value:+.2f}%p (비율 증감률과 구분)'
            elif previous.value == 0:
                item.comparison_note = '전년 동기 값 0: 증감률 계산 불가'
            else:
                item.yoy_percent = ((item.value-previous.value)/abs(previous.value)*100).quantize(Decimal('0.01'))
                item.comparison_note = '전년 동기 대비 Python 계산; 서로 다른 누적기간 비교 아님'
            item.source_ids = list(dict.fromkeys(item.source_ids+previous.source_ids))
    return items


def unavailable_metrics(status='unavailable', note='자료 제공자에 구조화 지표 수집 기능 없음'):
    return [Indicator(metric=k,status=status,note=note) for k in [*RULES,'영업이익률','차입금 합계(사채·리스 제외)',
                                                               '가동률','제품별 매출 비중','주요 고객 매출 비중']]


def collect_indicators(dart, company, request):
    key = (company['code'], request.as_of)
    candidates = dart.indicator_periods.get(key, [])
    if not candidates:
        return unavailable_metrics(note='기준일 내 정기보고서 또는 최신 재무자료 미확보'), []
    periods = sorted({(y,q) for y,q,_ in candidates},reverse=True)
    latest = periods[0]
    chosen = periods[:3]
    prior = (latest[0]-1,latest[1])
    if prior in periods and prior not in chosen:
        chosen.append(prior)
    bases = [b for code,day,y,q,b in dart.indicator_raw if (code,day,y,q)==(*key,*latest)]
    if not bases:
        return unavailable_metrics(note='최신 재무 기준(연결/별도) 미확정'), []
    basis, items, documents, extra_calls = bases[0], [], [], 0
    for year,quarter in chosen:
        raw_key = (*key,year,quarter,basis)
        try:
            if raw_key not in dart.indicator_raw:
                transport = dart.transport
                remaining = getattr(getattr(transport,'limits',dart.limits),'http_calls',20)-getattr(transport,'calls',0)
                if extra_calls >= 3 or remaining <= 6:
                    raise LimitExceeded('뉴스·공시 조회 예산 보존을 위해 재무 추가조회 중단')
                extra_calls += 1
                result = dart.json('fnlttSinglAcntAll.json',corp_code=company['corp_code'],bsns_year=year,
                                   reprt_code={1:'11013',2:'11012',3:'11014',4:'11011'}[quarter],
                                   fs_div='CFS' if basis=='연결' else 'OFS')
                dart.indicator_raw[raw_key] = result.get('list',[])
            values, sources = snapshot(dart.indicator_raw[raw_key],request,company['code'],year,quarter,basis)
        except (ProviderError,LimitExceeded):
            values = [x.model_copy(update={'year':year,'quarter':quarter,'basis':basis}) for x in
                      unavailable_metrics('fetch_failed','조회 실패 또는 HTTP 예산 제한; 미공개와 구분')[:len(RULES)+2]]
            sources = []
        items.extend(values)
        documents.extend(sources)
    items = compare_indicators(items)
    items += [Indicator(metric=k,status='unavailable',note='구조화 재무 API 대상 아님; 공시 본문·주석의 기업별 표 확인 필요. 미공개로 단정하지 않음')
              for k in ('가동률','제품별 매출 비중','주요 고객 매출 비중')]
    return items, documents
