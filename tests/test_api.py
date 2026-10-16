from unittest.mock import patch

from fastapi.testclient import TestClient

from agent.api import app
from agent.finance_agent import AgentResult


def test_health_returns_ok():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_ask_returns_agent_result_as_json():
    fake_result = AgentResult(
        answer="삼성전자의 영업이익률은 10%입니다.",
        sources=[{"report": "사업보고서", "rcept_no": "20250311000001", "url": "https://example.com"}],
        turns=2,
        finished=True,
    )
    with patch("agent.api._agent.ask", return_value=fake_result) as mock_ask:
        client = TestClient(app)
        resp = client.post("/ask", json={"question": "삼성전자 영업이익률 알려줘"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["answer"] == "삼성전자의 영업이익률은 10%입니다."
    assert body["sources"][0]["rcept_no"] == "20250311000001"
    assert body["turns"] == 2
    assert body["finished"] is True
    mock_ask.assert_called_once_with("삼성전자 영업이익률 알려줘")


def test_ask_returns_generic_500_without_leaking_exception_details():
    # 예외 메시지(DB 연결 문자열, 내부 경로 등)가 호출한 쪽에 그대로 노출되면 안 된다 -
    # 서버 로그에만 남기고 일반화된 메시지만 돌려준다.
    with patch("agent.api._agent.ask", side_effect=RuntimeError("postgresql://agent_app:secret@vector-db/agent_financial")):
        client = TestClient(app)
        resp = client.post("/ask", json={"question": "질문"})

    assert resp.status_code == 500
    assert "secret" not in resp.text
    assert "postgresql://" not in resp.text


def test_ask_rejects_missing_question_field():
    client = TestClient(app)
    resp = client.post("/ask", json={})
    assert resp.status_code == 422
