"""팀 재무 Agent(/financials) 연동 - DART 직접 파싱에 없는 당기순이익 보강."""
import json
from datetime import date
from decimal import Decimal
from urllib.error import URLError

import pytest

from app.http_client import ProviderError
from app.live_provider import LiveProvider
from app.request_planner import ServiceRequest
from app.team_finance_agent import fetch_financials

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


def test_fetch_financials_returns_financial_evidence_for_requested_year(monkeypatch):
    monkeypatch.setattr("app.team_finance_agent.urlopen", lambda req, timeout=None: FakeResponse(PAYLOAD))
    request = ServiceRequest(company="005930", as_of="2025-01-01")
    documents = fetch_financials("http://team-agent.internal", "삼성전자", "005930", request, only_year=2024)

    assert len(documents) == 3
    documents = [d for d in documents if d.financial.metric == "당기순이익"]
    evidence = documents[0]
    assert evidence.financial.metric == "당기순이익"
    assert evidence.financial.value == Decimal("34451.351")
    assert evidence.financial.unit == "억원" and evidence.financial.basis == "연결"
    assert evidence.financial.year == 2024 and evidence.financial.quarter == 4
    assert evidence.provider == "team-finance-agent"


def test_fetch_financials_excludes_future_years(monkeypatch):
    monkeypatch.setattr("app.team_finance_agent.urlopen", lambda req, timeout=None: FakeResponse(PAYLOAD))
    request = ServiceRequest(company="005930", as_of="2023-06-01")
    documents = fetch_financials("http://team-agent.internal", "삼성전자", "005930", request)
    assert [d.financial.year for d in documents] == [2023, 2023, 2023]


def test_fetch_financials_wraps_connection_failure(monkeypatch):
    def fail(req, timeout=None):
        raise URLError("connection refused")
    monkeypatch.setattr("app.team_finance_agent.urlopen", fail)
    request = ServiceRequest(company="005930", as_of="2025-01-01")
    with pytest.raises(ProviderError):
        fetch_financials("http://team-agent.internal", "삼성전자", "005930", request)


def test_fetch_financials_wraps_malformed_200_response(monkeypatch):
    # 연결은 성공했지만(200) 응답 스키마가 어긋난 경우도 ProviderError로 묶여야
    # live_provider.py의 except ProviderError가 잡아서 리포트 생성이 안 깨진다.
    malformed = {"years": {"2024": {"net_income": "존재하지않음"}}}
    monkeypatch.setattr("app.team_finance_agent.urlopen", lambda req, timeout=None: FakeResponse(malformed))
    request = ServiceRequest(company="005930", as_of="2025-01-01")
    with pytest.raises(ProviderError):
        fetch_financials("http://team-agent.internal", "삼성전자", "005930", request)


def test_live_provider_collects_annual_history_without_team_agent(monkeypatch):
    monkeypatch.setenv('FINANCE_DART_API_KEY', 'fixture')
    monkeypatch.setenv('FINANCE_TEAM_AGENT_URL', 'http://must-not-call')
    provider = LiveProvider()
    provider.company = {'name':'삼성전자', 'code':'005930', 'corp_code':'00126380'}
    request = ServiceRequest(company='005930', as_of='2026-10-19')
    calls = []
    monkeypatch.setattr('app.annual_history.collect', lambda *args,**kwargs: calls.append(args) or [])
    monkeypatch.setattr(provider.dart, 'financials', lambda *args,**kwargs: [])
    monkeypatch.setattr('app.team_finance_agent.urlopen', lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError('write-capable team API used')))
    assert provider.fetch('financial', request, '005930') == []
    assert provider.fetch('financial', request, '005930', 'previous_year') == []
    assert len(calls) == 1
    assert provider.financial_history_sources('005930', request.as_of) == []


def test_all_metrics_preserve_zero_losses_and_missing_values(monkeypatch):
    payload = {"years": {"2024": {"revenue": 0, "operating_income": -100000000, "net_income": None}}}
    monkeypatch.setattr("app.team_finance_agent.urlopen", lambda req, timeout=None: FakeResponse(payload))
    docs = fetch_financials("http://team-agent.internal", "삼성전자", "005930",
                            ServiceRequest(company="005930", as_of="2025-10-01"))
    assert [(d.financial.metric, d.financial.value) for d in docs] == [
        ("매출액", Decimal(0)), ("영업이익", Decimal(-1))]


def test_provider_preserves_quarterly_dart_evidence(monkeypatch):
    monkeypatch.setenv('FINANCE_DART_API_KEY', 'fixture')
    provider = LiveProvider()
    provider.company = {'name':'삼성전자', 'code':'005930', 'corp_code':'00126380'}
    request = ServiceRequest(company='005930', as_of='2026-10-19')
    marker = object()
    monkeypatch.setattr('app.annual_history.collect', lambda *args,**kwargs: [])
    monkeypatch.setattr(provider.dart, 'financials', lambda *args: [marker])
    assert provider.fetch('financial', request, '005930') == [marker]
