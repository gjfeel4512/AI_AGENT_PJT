"""메인 화면 지수 캐러셀용 fetch_index_quote/fetch_all_indices 최소 검증."""
from types import SimpleNamespace

from index_quotes import fetch_all_indices, fetch_index_quote


def _auth():
    return SimpleNamespace(headers=lambda tr_id: {'tr_id': tr_id})


def _session(output):
    return SimpleNamespace(get=lambda url, **kw: SimpleNamespace(
        raise_for_status=lambda: None, json=lambda: {'output': output}))


def test_fetch_index_quote_applies_down_sign():
    output = {'bstp_nmix_prpr': '2,650.12', 'bstp_nmix_prdy_vrss': '5.30',
              'bstp_nmix_prdy_ctrt': '0.20', 'prdy_vrss_sign': '4'}
    result = fetch_index_quote('0001', '코스피', auth=_auth(), session=_session(output))
    assert result == {'code': '0001', 'name': '코스피', 'value': '2650.12',
                      'change': '-5.30', 'change_rate': '-0.20'}


def test_fetch_index_quote_applies_up_sign():
    output = {'bstp_nmix_prpr': '800.00', 'bstp_nmix_prdy_vrss': '3.00',
              'bstp_nmix_prdy_ctrt': '0.40', 'prdy_vrss_sign': '2'}
    result = fetch_index_quote('1001', '코스닥', auth=_auth(), session=_session(output))
    assert result['change'] == '3.00' and result['change_rate'] == '0.40'


def test_fetch_all_indices_keeps_other_results_when_one_fails():
    class FlakySession:
        def get(self, url, params, **kw):
            if params['FID_INPUT_ISCD'] == '1001':
                raise ValueError('지수 응답이 숫자가 아닙니다')
            return SimpleNamespace(raise_for_status=lambda: None,
                                   json=lambda: {'output': {'bstp_nmix_prpr': '100',
                                       'bstp_nmix_prdy_vrss': '0', 'bstp_nmix_prdy_ctrt': '0',
                                       'prdy_vrss_sign': '3'}})

    results = fetch_all_indices(auth=_auth(), session=FlakySession())
    assert [r['code'] for r in results] == ['0001', '1001', '2001']
    assert 'error' in results[1] and 'error' not in results[0]
