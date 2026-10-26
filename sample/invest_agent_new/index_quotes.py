"""메인 화면 지수 캐러셀(코스피/코스닥/코스피200)용 KIS 국내업종 현재지수 조회.
자연어 질문 라우팅(ontology/LangGraph)을 거치지 않는 고정된 조회라 quote_executor.py의
일반화된 경로 대신 이 파일에서 직접 호출한다 - kis.inquire_index_price(capabilities.yaml)의
tr_id/path를 그대로 쓴다."""
from decimal import Decimal, InvalidOperation

import requests

from execution_trace import traced
from master.auth_kis import BASE

INDEX_PATH = '/uapi/domestic-stock/v1/quotations/inquire-index-price'
INDEX_TR_ID = 'FHPUP02100000'
# master/upjong.csv 기준 코드(구분,업종코드,업종명): "0,0001,종합"(코스피) "1,1001,KOSDAQ" "2,2001,KOSPI200"
INDICES = [{'code': '0001', 'name': '코스피'}, {'code': '1001', 'name': '코스닥'},
           {'code': '2001', 'name': 'KOSPI 200'}]


def _signed_decimal(raw, sign):
    try:
        value = Decimal(str(raw).replace(',', ''))
    except (InvalidOperation, TypeError):
        raise ValueError('지수 응답이 숫자가 아닙니다')
    sign = str(sign or '').strip()
    if sign in ('1', '2'):
        return abs(value)
    if sign in ('4', '5'):
        return -abs(value)
    if sign == '3':
        return Decimal(0)
    raise ValueError('알 수 없는 전일대비 부호')


@traced('index_quotes.py · fetch_index_quote')
def fetch_index_quote(code, name, *, auth, session=requests):
    response = session.get(BASE + INDEX_PATH,
                           params={'FID_COND_MRKT_DIV_CODE': 'U', 'FID_INPUT_ISCD': code},
                           headers=auth.headers(INDEX_TR_ID), timeout=(10, 30))
    response.raise_for_status()
    output = response.json().get('output') or {}
    sign = output.get('prdy_vrss_sign')
    return {
        'code': code, 'name': name,
        'value': str(Decimal(str(output['bstp_nmix_prpr']).replace(',', ''))),
        'change': str(_signed_decimal(output.get('bstp_nmix_prdy_vrss'), sign)),
        'change_rate': str(_signed_decimal(output.get('bstp_nmix_prdy_ctrt'), sign)),
    }


@traced('index_quotes.py · fetch_all_indices')
def fetch_all_indices(*, auth, session=requests):
    """하나가 실패해도 나머지는 계속 반환한다 - 캐러셀 카드 하나가 비는 것이 전체 비노출보다 낫다."""
    results = []
    for index in INDICES:
        try:
            results.append(fetch_index_quote(index['code'], index['name'], auth=auth, session=session))
        except (ValueError, KeyError, requests.RequestException) as exc:
            results.append({'code': index['code'], 'name': index['name'], 'error': str(exc)})
    return results
