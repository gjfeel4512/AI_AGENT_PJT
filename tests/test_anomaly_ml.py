"""IsolationForest 기반 다변량 이상치 탐지 (agent/financial/anomaly_ml.py) 테스트.

DART/DB 없이, find_company/fetch_key_accounts_range만 흉내내는 가짜 클라이언트로 검증한다.
"""
from unittest.mock import patch

from agent.financial.anomaly_ml import MIN_SAMPLE_SIZE, detect_multivariate_anomaly
from agent.financial.dart_financials import CorpInfo


def _normal_accounts() -> dict:
    return {
        "revenue": 1000, "operating_income": 100, "net_income": 80,
        "total_assets": 1000, "total_equity": 500,
        "total_liabilities": 500, "current_assets": 300, "current_liabilities": 150,
    }


def _outlier_accounts() -> dict:
    # 6개 비율 전부(영업이익률/순이익률/ROE/ROA/부채비율/유동비율)가 정상 범위에서 크게 벗어남
    return {
        "revenue": 1000, "operating_income": 900, "net_income": 850,
        "total_assets": 1000, "total_equity": 950,
        "total_liabilities": 50, "current_assets": 2700, "current_liabilities": 100,
    }


def _years(num_years: int, outlier_year: str | None = None) -> dict[str, dict]:
    return {
        str(y): _outlier_accounts() if str(y) == outlier_year else _normal_accounts()
        for y in range(2015, 2015 + num_years)
    }


class _FakeClient:
    def __init__(self, company_years: dict[str, dict[str, dict]]):
        self._company_years = company_years

    def find_company(self, stock_code):
        return [CorpInfo(stock_code, stock_code, stock_code, "20250101")]

    def fetch_key_accounts_range(self, corp_code, latest_year, num_years, fs_div):
        return self._company_years.get(corp_code, {})


_FIVE_PEERS_PLUS_TARGET = [{"stock_code": f"P{i}", "name": f"피어{i}", "sector": "IT"} for i in range(1, 6)] + [
    {"stock_code": "TARGET", "name": "타깃", "sector": "IT"}
]


@patch("agent.financial.anomaly_ml.PILOT_COMPANIES", _FIVE_PEERS_PLUS_TARGET)
def test_detect_multivariate_anomaly_flags_clear_outlier_year():
    company_years = {f"P{i}": _years(8) for i in range(1, 6)}
    company_years["TARGET"] = _years(8, outlier_year="2022")
    client = _FakeClient(company_years)

    result = detect_multivariate_anomaly(client, "IT", "TARGET", 2022)
    assert result["is_anomaly"] is True
    assert result["sample_size"] >= MIN_SAMPLE_SIZE
    assert result["method"] == "isolation_forest"
    assert "note" in result


@patch("agent.financial.anomaly_ml.PILOT_COMPANIES", _FIVE_PEERS_PLUS_TARGET)
def test_detect_multivariate_anomaly_does_not_flag_normal_year():
    company_years = {f"P{i}": _years(8) for i in range(1, 6)}
    company_years["TARGET"] = _years(8, outlier_year="2022")
    client = _FakeClient(company_years)

    result = detect_multivariate_anomaly(client, "IT", "TARGET", 2021)
    assert result["is_anomaly"] is False
    assert "note" not in result


def test_detect_multivariate_anomaly_unsupported_sector_returns_none():
    client = _FakeClient({})
    assert detect_multivariate_anomaly(client, "금융", "105560", 2024) is None


@patch("agent.financial.anomaly_ml.PILOT_COMPANIES", [{"stock_code": "ONLY1", "name": "하나뿐", "sector": "IT"}])
def test_detect_multivariate_anomaly_returns_none_when_sample_too_small():
    client = _FakeClient({"ONLY1": _years(3)})
    assert detect_multivariate_anomaly(client, "IT", "ONLY1", 2016) is None
