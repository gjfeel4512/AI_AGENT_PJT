from unittest.mock import MagicMock, patch

import pytest

from agent.financial.dart_financials import (
    CorpInfo,
    FS_CONSOLIDATED,
    FinancialClient,
    _load_company_aliases,
    parse_amount,
    parse_key_accounts,
)
from agent.financial.ratios import compute_ratio
from tests.conftest import make_rows


@pytest.mark.parametrize(
    "raw,expected",
    [("1,234", 1234), ("-1,234", -1234), ("(1,234)", -1234), ("-", None), ("", None), (None, None), ("abc", None)],
)
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == expected


def test_parse_key_accounts_three_years():
    data = parse_key_accounts(make_rows(), 2024)
    assert data["fs_div"] == "CFS"
    assert data["rcept_no"] == "20250311000001"
    assert set(data["years"]) == {"2024", "2023", "2022"}
    assert data["years"]["2024"]["revenue"] == 3_000_000
    assert data["years"]["2022"]["operating_income"] == 100_000


def test_parse_key_accounts_falls_back_to_separate():
    data = parse_key_accounts(make_rows("OFS"), 2024, "CFS")
    assert data["fs_div"] == "OFS"


def test_compute_ratio_values():
    accounts = parse_key_accounts(make_rows(), 2024)["years"]["2024"]
    assert compute_ratio("operating_margin", accounts)["value_pct"] == 10.0
    assert compute_ratio("debt_ratio", accounts)["value_pct"] == 50.0
    assert compute_ratio("roe", accounts)["value_pct"] == 12.0
    assert compute_ratio("current_ratio", accounts)["value_pct"] == 300.0


def test_compute_ratio_missing_or_zero_is_not_guessed():
    missing = compute_ratio("operating_margin", {"operating_income": 10, "revenue": None})
    assert missing["value_pct"] is None and "note" in missing
    zero = compute_ratio("debt_ratio", {"total_liabilities": 10, "total_equity": 0})
    assert zero["value_pct"] is None and "note" in zero


def test_compute_ratio_unknown_type():
    with pytest.raises(ValueError):
        compute_ratio("per", {})


def test_load_company_aliases_parses_nickname_and_prefix_rows(tmp_path):
    # 팀원이 코드 수정 없이 CSV 한 줄만 추가해도 반영되는지 - 별칭을 하드코딩에서 뺀 이유.
    path = tmp_path / "company_aliases.csv"
    path.write_text(
        "type,key,value\nnickname,현대차,현대자동차\nprefix,SK,에스케이\ngroup,삼성,삼성전자|삼성생명\n",
        encoding="utf-8",
    )
    nicknames, prefixes, groups = _load_company_aliases(path)
    assert nicknames == {"현대차": "현대자동차"}
    assert prefixes == (("SK", "에스케이"),)
    assert groups == {"삼성": ["삼성전자", "삼성생명"]}


def test_corp_index_includes_unlisted_companies(tmp_path):
    # 비바리퍼블리카(토스)처럼 stock_code가 없는 대형 비상장사도 검색 대상에 남아야 한다
    # (2026-10, 상장사만 거르던 필터를 없앰 - 실제로 토스는 2023년부터 사업보고서 데이터가 있음)
    client = FinancialClient(api_key="test-key", cache_dir=str(tmp_path))
    client.fetch_corp_codes = lambda: [
        CorpInfo("00000001", "상장사", "005930", "20250101"),
        CorpInfo("00000002", "비상장사", None, "20250101"),
    ]
    index = client.corp_index()
    assert {c.corp_name for c in index} == {"상장사", "비상장사"}


# --- fetch_key_accounts의 Postgres 캐시 계층 (DB는 항상 mock, 실제 연결 없음) -----------

def _client_with_fake_dart():
    client = FinancialClient(api_key="test-key")
    fake_response = MagicMock()
    fake_response.json.return_value = {"status": "000", "list": make_rows()}
    client._get = MagicMock(return_value=fake_response)
    return client


def test_fetch_key_accounts_uses_db_cache_without_hitting_dart():
    client = _client_with_fake_dart()
    cached_payload = {"fs_div": "CFS", "rcept_no": "cached", "years": {"2024": {}}}
    with patch("pipeline.db.get_cursor"), patch("pipeline.db.get_cached_accounts", return_value=cached_payload):
        result = client.fetch_key_accounts("00000001", 2024, FS_CONSOLIDATED)
    assert result == cached_payload
    client._get.assert_not_called()


def test_fetch_key_accounts_falls_back_to_dart_when_db_unavailable():
    client = _client_with_fake_dart()
    with patch("pipeline.db.get_cursor", side_effect=RuntimeError("DB 연결 실패")):
        result = client.fetch_key_accounts("00000001", 2024, FS_CONSOLIDATED)
    assert result["years"]["2024"]["revenue"] == 3_000_000
    client._get.assert_called_once()


def test_fetch_key_accounts_writes_db_cache_after_live_fetch():
    client = _client_with_fake_dart()
    with patch("pipeline.db.get_cursor"), \
         patch("pipeline.db.get_cached_accounts", return_value=None), \
         patch("pipeline.db.set_cached_accounts") as mock_set:
        client.fetch_key_accounts("00000001", 2024, FS_CONSOLIDATED)
    assert mock_set.called


# --- fetch_key_accounts_range: bsns_year를 3씩 건너뛰며 호출해서 10개년을 모은다 -----------

def test_fetch_key_accounts_range_merges_spaced_calls_into_full_window():
    client = _client_with_fake_dart()
    with patch("pipeline.db.get_cursor"), patch("pipeline.db.get_cached_accounts", return_value=None), \
         patch("pipeline.db.set_cached_accounts"):
        years = client.fetch_key_accounts_range("00000001", latest_year=2024, num_years=10)
    assert set(years) == {str(y) for y in range(2015, 2025)}
    assert years["2024"]["revenue"] == 3_000_000


def test_fetch_key_accounts_range_drops_the_whole_call_window_on_no_data():
    from agent.financial.dart_financials import NoDataError

    client = FinancialClient(api_key="test-key")

    def fake_fetch(corp_code, bsns_year, fs_div=FS_CONSOLIDATED):
        if bsns_year == 2021:  # 이 호출이 커버할 2021/2020/2019가 통째로 빠져야 한다
            raise NoDataError("상장 전")
        return parse_key_accounts(make_rows(), bsns_year, fs_div)

    client.fetch_key_accounts = fake_fetch
    years = client.fetch_key_accounts_range("00000001", latest_year=2024, num_years=10)
    assert set(years) == {"2024", "2023", "2022", "2018", "2017", "2016", "2015"}


# --- fetch_financial_indicators: DART 자체 계산 재무지표(수익성/안정성/성장성/활동성) ------

def _indicator_response(items):
    return MagicMock(json=lambda: {"status": "000", "list": items})


def test_fetch_financial_indicators_parses_and_filters_empty_values():
    client = FinancialClient(api_key="test-key")
    # 호출 순서는 INDICATOR_CATEGORIES 순서(수익성/안정성/성장성/활동성) 그대로
    client._get = MagicMock(side_effect=[
        _indicator_response([
            {"idx_nm": "순이익률", "idx_val": "13.551"},
            {"idx_nm": "세전계속사업이익률", "idx_val": ""},  # 빈 값은 빠져야 함
        ]),
        _indicator_response([{"idx_nm": "부채비율", "idx_val": "29.937"}]),
        _indicator_response([{"idx_nm": "매출액증가율(YoY)", "idx_val": "10.88"}]),
        _indicator_response([{"idx_nm": "총자산회전율", "idx_val": "61.695"}]),
    ])

    result = client.fetch_financial_indicators("00126380", 2025)

    assert result == {
        "수익성": {"순이익률": 13.551},
        "안정성": {"부채비율": 29.937},
        "성장성": {"매출액증가율(YoY)": 10.88},
        "활동성": {"총자산회전율": 61.695},
    }


def test_fetch_financial_indicators_skips_category_with_no_data():
    client = FinancialClient(api_key="test-key")
    client._get = MagicMock(side_effect=[
        MagicMock(json=lambda: {"status": "013", "message": "조회된 데이타가 없습니다."}),  # 수익성 없음
        _indicator_response([{"idx_nm": "부채비율", "idx_val": "29.937"}]),
        MagicMock(json=lambda: {"status": "013"}),
        MagicMock(json=lambda: {"status": "013"}),
    ])

    result = client.fetch_financial_indicators("00126380", 2025)

    assert result == {"안정성": {"부채비율": 29.937}}


def test_fetch_financial_indicators_raises_on_real_api_error():
    from pipeline.dart_client import DartApiError

    client = FinancialClient(api_key="test-key")
    client._get = MagicMock(return_value=MagicMock(json=lambda: {"status": "800", "message": "서버 오류"}))

    with pytest.raises(DartApiError):
        client.fetch_financial_indicators("00126380", 2025)
