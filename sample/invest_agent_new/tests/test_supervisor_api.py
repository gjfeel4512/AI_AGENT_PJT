"""api.py(Supervisor HTTP 래퍼) 테스트. KIS/Bedrock 네트워크는 전부 mock -
tests/conftest.py의 autouse 픽스처가 ontology.load()용 마스터 CSV는 이미 가짜로 깔아준다."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    with patch("api.KisAuth.from_env", return_value=SimpleNamespace(headers=lambda tr: {})), \
         patch("api.initialize_masters", return_value={"stocks": 1, "sectors": 1, "calendar_days": 365}):
        import api
        with TestClient(api.app) as test_client:
            yield test_client


class _FakeLLM:
    """BedrockLLM(model) 생성을 흉내낸다 - with문(컨텍스트 매니저)으로 쓰이므로
    __enter__/__exit__이 필요하다(SimpleNamespace 인스턴스에 속성으로 달면 안 됨 -
    with문은 던더 메서드를 타입에서 찾는다)."""
    def __init__(self, model=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_health_returns_ok(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_ask_routes_financial_question_through_supervisor(client):
    def fake_build_graph(onto, llm, model, *, quote_executor=None, history_executor=None,
                         financial_executor=None, models=None, **kwargs):
        assert financial_executor is not None  # /ask가 재무 Agent 연결을 실제로 넘기는지 확인

        class FakeGraph:
            def invoke(self, state, config=None):
                return {"answer": "삼성전자 부채비율은 27%입니다.", "blocked": False}

        return FakeGraph()

    with patch("api.build_graph", side_effect=fake_build_graph), \
         patch("api.BedrockLLM", _FakeLLM):
        resp = client.post("/ask", json={"question": "삼성전자 부채비율 알려줘"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["answer"] == "삼성전자 부채비율은 27%입니다."
    assert body["finished"] is True
    assert body["sources"] == []
    # 이번 턴이 messages에 담겨서 다음 질문의 history로 돌려줄 수 있어야 한다.
    assert body["messages"] == [{"question": "삼성전자 부채비율 알려줘", "answer": "삼성전자 부채비율은 27%입니다."}]


def test_ask_passes_prior_turns_into_graph_state(client):
    captured = {}

    def fake_build_graph(onto, llm, model, **kwargs):
        class FakeGraph:
            def invoke(self, state, config=None):
                captured["state"] = state
                return {"answer": "비교 결과", "blocked": False}

        return FakeGraph()

    prior = [{"question": "삼성전자 작년 영업이익률", "answer": "13.07%입니다."}]
    with patch("api.build_graph", side_effect=fake_build_graph), \
         patch("api.BedrockLLM", _FakeLLM):
        resp = client.post("/ask", json={"question": "재작년이랑 비교하면?", "history": prior})

    assert resp.status_code == 200
    assert captured["state"]["prior_turns"] == prior
    assert resp.json()["messages"] == [*prior, {"question": "재작년이랑 비교하면?", "answer": "비교 결과"}]


def test_ask_rejects_oversized_question(client):
    assert client.post("/ask", json={"question": "a" * 2001}).status_code == 422


def test_ask_rejects_oversized_history(client):
    assert client.post("/ask", json={"question": "질문", "history": [{}] * 21}).status_code == 422


def test_ask_returns_generic_500_without_leaking_exception_details(client):
    with patch("api.build_graph", side_effect=RuntimeError("APP_SECRET_REAL=abcd1234")), \
         patch("api.BedrockLLM", _FakeLLM):
        resp = client.post("/ask", json={"question": "질문"})

    assert resp.status_code == 500
    assert "abcd1234" not in resp.text


def test_ui_is_served_from_same_origin(client):
    assert client.get("/ui/").status_code == 200
