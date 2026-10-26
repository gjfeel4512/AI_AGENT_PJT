"""Five completed fiscal years: SELECT-only team cache, then report-only DART fallback."""
import os
import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from .dart import amount, publication
from .schemas import Evidence, Financial, KST
from .http_client import ProviderError
from .harness import LimitExceeded

METRICS = {
    '매출액': ('revenue', {'ifrs-full_Revenue'}, {'매출액', '수익(매출액)', '영업수익'}),
    '영업이익': ('operating_income', {'dart_OperatingIncomeLoss'}, {'영업이익', '영업이익(손실)'}),
    '당기순이익': ('net_income', {'ifrs-full_ProfitLoss'}, {'당기순이익', '당기순이익(손실)', '연결당기순이익'}),
}


def read_team_cache(corp_code, years):
    import psycopg
    # Reuse team connection settings without importing its write-capable financial client.
    settings = {}
    for parent in Path(__file__).resolve().parents:
        if (parent / 'pipeline/db/schema.sql').exists():
            from dotenv import dotenv_values
            settings = dotenv_values(parent / '.env')
            break
    settings.update(os.environ)
    dsn = settings.get('FINANCE_TEAM_DATABASE_URL')
    if dsn:
        kwargs = {'conninfo': dsn}
    elif all(settings.get('VECTOR_DB_' + k) for k in ('NAME', 'USER', 'PASSWORD')):
        kwargs = dict(host=settings.get('VECTOR_DB_HOST', '127.0.0.1'),
                      port=settings.get('VECTOR_DB_PORT', '5433'),
                      dbname=settings['VECTOR_DB_NAME'], user=settings['VECTOR_DB_USER'],
                      password=settings['VECTOR_DB_PASSWORD'])
    else:
        raise ProviderError('팀 실적 DB 연결 설정 없음; DART로 보완')
    with psycopg.connect(**kwargs, connect_timeout=3,
                         options='-c default_transaction_read_only=on -c statement_timeout=4000') as conn:
        with conn.cursor() as cursor:
            cursor.execute('SELECT bsns_year, payload FROM agent_financial_cache '
                           'WHERE corp_code=%s AND bsns_year BETWEEN %s AND %s '
                           'AND fs_type=%s ORDER BY bsns_year DESC',
                           (corp_code, min(years), max(years), 'CFS'))
            return cursor.fetchall()


def evidence(code, year, metric, value, receipt, provider):
    sid = f'ANNUAL-{provider}-{receipt}-{year}-{metric}'
    return Evidence(source_id=sid, company_code=code, kind='financial',
        title=f'{year}년 연결 연간 {metric}',
        url=f'https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}',
        published_at=publication(receipt[:8]), published_precision='date',
        collected_at=datetime.now(KST), coverage='body', event_id=sid, provider=provider,
        content=f'{year}년 연결 연간 {metric} {value}원. 출처: {provider}; 접수번호 {receipt}.',
        financial=Financial(metric=metric, value=value / Decimal(100000000),
                            unit='억원', basis='연결', year=year, quarter=4, period='누적'))


def valid_receipt(receipt, request):
    try:
        return bool(re.fullmatch(r'\d{14}', str(receipt))) and publication(str(receipt)[:8]).date() <= request.as_of
    except ValueError:
        return False


def collect(dart, company, request, reader=None, supplied=()):
    years = list(range(request.as_of.year - 5, request.as_of.year))
    selected = {(d.financial.year,d.financial.metric):d for d in supplied
                if d.financial and d.company_code==company['code'] and d.financial.year in years
                and d.financial.quarter==4 and d.financial.period=='누적'
                and d.financial.basis=='연결' and d.financial.metric in METRICS}
    if len(selected)==len(years)*len(METRICS):
        return [selected[(y,m)] for y in years for m in METRICS]
    try:
        cached = (reader or read_team_cache)(company['corp_code'], years)
    except Exception:
        cached = []
        dart.warnings.append('팀 실적 DB 조회 불가: DART로 연간 실적 보완; DB 저장 없음')
    for _, payload in cached:
        receipt = payload.get('rcept_no')
        if payload.get('fs_div') != 'CFS' or not valid_receipt(receipt, request):
            continue
        for year_text, accounts in payload.get('years', {}).items():
            if str(year_text) not in {str(y) for y in years}:
                continue
            year = int(year_text)
            for metric, (key, _, _) in METRICS.items():
                raw = accounts.get(key)
                value = amount(str(raw)) if raw is not None else None
                if value is not None and value.is_finite():
                    selected.setdefault((year, metric), evidence(company['code'], year, metric, value, receipt, 'team-db'))
    for year in reversed(years):
        missing = [m for m in METRICS if (year, m) not in selected]
        if not missing:
            continue
        try:
            rows = dart.json('fnlttSinglAcntAll.json', corp_code=company['corp_code'],
                             bsns_year=year, reprt_code='11011', fs_div='CFS').get('list', [])
        except (ProviderError, LimitExceeded, ValueError):
            dart.warnings.append(f'{year}년 연간 실적 보완 조회 실패 또는 호출 한도; 미확보 유지')
            continue
        for metric in missing:
            _, ids, names = METRICS[metric]
            candidates = [r for r in rows if r.get('sj_div') in ('IS', 'CIS')
                and r.get('fs_div', 'CFS') == 'CFS' and r.get('currency') == 'KRW'
                and str(r.get('bsns_year', year)) == str(year) and r.get('reprt_code', '11011') == '11011'
                and (r.get('account_id') in ids or r.get('account_nm', '').replace(' ', '') in names)
                and valid_receipt(r.get('rcept_no'), request)]
            standard = [r for r in candidates if r.get('account_id') in ids]
            candidates = standard or candidates
            if any(r.get('sj_div') == 'IS' for r in candidates):
                candidates = [r for r in candidates if r.get('sj_div') == 'IS']
            valid = [(amount(r.get('thstrm_amount')), r['rcept_no']) for r in candidates]
            valid = [(v, r) for v, r in valid if v is not None and v.is_finite()]
            if len(set(valid)) == 1:
                value, receipt = valid[0]
                selected[(year, metric)] = evidence(company['code'], year, metric, value, receipt, 'opendart')
    return [selected[(y, m)] for y in years for m in METRICS if (y, m) in selected]
