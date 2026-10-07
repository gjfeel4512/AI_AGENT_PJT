import pytest

from agent.financial.dart_financials import parse_amount, parse_key_accounts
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
