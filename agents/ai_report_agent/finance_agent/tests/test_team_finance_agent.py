"""팀 재무 Agent(/financials) 연동 - DART 직접 파싱에 없는 당기순이익 보강."""
import json
from datetime import date
from decimal import Decimal
from urllib.error import URLError

import pytest

from app.http_client import ProviderError
from app.live_provider import LiveProvider
from app.request_planner import ServiceRequest
from app.team_finance_agent import fetch_net_income

PAYLOAD = {
    "company": "삼성전자", "stock_code": "005930", "unit": "원",
    "years": {
        "2023": {"revenue": 1, "operating_income": 1, "net_income": 1548710000000},
        "2024": {"revenue": 1, "operating_income": 1, "net_income": 3445135100000},
    },
}


class FakeResponse:
    def __init__(self, payload):
        self._body = json.dumps(payload).encode()

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_fetch_net_income_returns_financial_evidence_for_requested_year(monkeypatch):
    monkeypatch.setattr("app.team_finance_agent.urlopen", lambda req, timeout=None: FakeResponse(PAYLOAD))
    request = ServiceRequest(company="005930", as_of="2025-01-01")
    documents = fetch_net_income("http://team-agent.internal", "삼성전자", "005930", request, only_year=2024)

    assert len(documents) == 1
    evidence = documents[0]
    assert evidence.financial.metric == "당기순이익"
    assert evidence.financial.value == Decimal("34451.351")
    assert evidence.financial.unit == "억원" and evidence.financial.basis == "연결"
    assert evidence.financial.year == 2024 and evidence.financial.quarter == 4
    assert evidence.provider == "team-finance-agent"


def test_fetch_net_income_excludes_future_years(monkeypatch):
    monkeypatch.setattr("app.team_finance_agent.urlopen", lambda req, timeout=None: FakeResponse(PAYLOAD))
    request = ServiceRequest(company="005930", as_of="2023-06-01")
    documents = fetch_net_income("http://team-agent.internal", "삼성전자", "005930", request)
    assert [d.financial.year for d in documents] == [2023]


def test_fetch_net_income_wraps_connection_failure(monkeypatch):
    def fail(req, timeout=None):
        raise URLError("connection refused")
    monkeypatch.setattr("app.team_finance_agent.urlopen", fail)
    request = ServiceRequest(company="005930", as_of="2025-01-01")
    with pytest.raises(ProviderError):
        fetch_net_income("http://team-agent.internal", "삼성전자", "005930", request)


def test_fetch_net_income_wraps_malformed_200_response(monkeypatch):
    # 연결은 성공했지만(200) 응답 스키마가 어긋난 경우도 ProviderError로 묶여야
    # live_provider.py의 except ProviderError가 잡아서 리포트 생성이 안 깨진다.
    malformed = {"years": {"2024": {"net_income": "존재하지않음"}}}
    monkeypatch.setattr("app.team_finance_agent.urlopen", lambda req, timeout=None: FakeResponse(malformed))
    request = ServiceRequest(company="005930", as_of="2025-01-01")
    with pytest.raises(ProviderError):
        fetch_net_income("http://team-agent.internal", "삼성전자", "005930", request)


def test_live_provider_appends_net_income_when_team_agent_configured(monkeypatch):
    monkeypatch.setenv("FINANCE_DART_API_KEY", "fixture")
    monkeypatch.setenv("FINANCE_TEAM_AGENT_URL", "http://team-agent.internal")
    provider = LiveProvider()
    provider.company = {"name": "삼성전자", "code": "005930"}
    request = ServiceRequest(company="005930", as_of="2025-01-01")

    monkeypatch.setattr(provider.dart, "financials", lambda company, req, target: [])
    provider.dart.financial_year[("005930", date(2025, 1, 1))] = 2024
    monkeypatch.setattr("app.team_finance_agent.urlopen", lambda req, timeout=None: FakeResponse(PAYLOAD))

    documents = provider.fetch("financial", request, "005930")
    assert [d.financial.year for d in documents] == [2024]


def test_live_provider_keeps_dart_results_when_team_agent_fails(monkeypatch):
    monkeypatch.setenv("FINANCE_DART_API_KEY", "fixture")
    monkeypatch.setenv("FINANCE_TEAM_AGENT_URL", "http://team-agent.internal")
    provider = LiveProvider()
    provider.company = {"name": "삼성전자", "code": "005930"}
    request = ServiceRequest(company="005930", as_of="2025-01-01")

    monkeypatch.setattr(provider.dart, "financials", lambda company, req, target: ["dart-doc"])
    provider.dart.financial_year[("005930", date(2025, 1, 1))] = 2024

    def fail(req, timeout=None):
        raise URLError("connection refused")
    monkeypatch.setattr("app.team_finance_agent.urlopen", fail)

    documents = provider.fetch("financial", request, "005930")
    assert documents == ["dart-doc"]
    assert any("팀 재무 Agent" in warning for warning in provider.warnings)
