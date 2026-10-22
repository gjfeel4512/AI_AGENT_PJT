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
        messages=[{"role": "user", "content": "삼성전자 영업이익률 알려줘"},
                  {"role": "assistant", "content": "삼성전자의 영업이익률은 10%입니다."}],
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
    assert body["messages"] == fake_result.messages
    mock_ask.assert_called_once_with("삼성전자 영업이익률 알려줘", history=[])


def test_ask_passes_through_history_for_follow_up_questions():
    # 화면(또는 CLI)이 이전 턴의 messages를 그대로 돌려보내면 그 대화에 이어서 답해야 한다 -
    # 서버는 세션을 안 들고 있으니 history를 안 넘기면 FinancialAgent는 매번 새 대화로 취급한다.
    prior_turn = [{"role": "user", "content": "삼성전자 영업이익률 알려줘"},
                  {"role": "assistant", "content": "10%입니다."}]
    fake_result = AgentResult(answer="작년보다 2%p 올랐습니다.", messages=[*prior_turn,
        {"role": "user", "content": "작년과 비교하면?"}, {"role": "assistant", "content": "작년보다 2%p 올랐습니다."}])
    with patch("agent.api._agent.ask", return_value=fake_result) as mock_ask:
        client = TestClient(app)
        resp = client.post("/ask", json={"question": "작년과 비교하면?", "history": prior_turn})

    assert resp.status_code == 200
    mock_ask.assert_called_once_with("작년과 비교하면?", history=prior_turn)
    assert resp.json()["messages"] == fake_result.messages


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


def test_ask_rejects_oversized_question_and_history():
    # 상한 없으면 호출하는 쪽이 거대한 질문/히스토리를 보내서 LLM 토큰 비용을 그대로
    # 증폭시킬 수 있다(보안 리뷰 지적) - 422로 막혀야 한다.
    client = TestClient(app)
    assert client.post("/ask", json={"question": "a" * 2001}).status_code == 422
    assert client.post("/ask", json={"question": "질문", "history": [{"role": "user"}] * 41}).status_code == 422


def test_financials_returns_structured_years():
    fake_result = {
        "company": "삼성전자", "stock_code": "005930", "unit": "원",
        "years": {"2024": {"revenue": 1000, "operating_income": 100, "net_income": 80}},
    }
    # _get_dart_client도 같이 patch한다 - 안 하면 DART_API_KEY 없는 환경(CI)에서
    # FinancialClient() 생성 자체가 터져서, get_financial_statements_range를 patch해도
    # 그 전에 500이 난다.
    with patch("agent.api._get_dart_client", return_value="fake-client"), \
         patch("agent.api.get_financial_statements_range", return_value=fake_result) as mock_fn:
        client = TestClient(app)
        resp = client.post("/financials", json={"company": "삼성전자", "years": 5})

    assert resp.status_code == 200
    body = resp.json()
    assert body["years"]["2024"] == {"revenue": 1000, "operating_income": 100, "net_income": 80}
    mock_fn.assert_called_once_with("fake-client", "삼성전자", 5)


def test_financials_returns_404_for_unknown_company():
    with patch("agent.api._get_dart_client", return_value="fake-client"), \
         patch("agent.api.get_financial_statements_range", return_value={"error": "회사를 찾지 못했습니다."}):
        client = TestClient(app)
        resp = client.post("/financials", json={"company": "없는회사"})

    assert resp.status_code == 404
    assert resp.json()["detail"] == "회사를 찾지 못했습니다."


def test_financials_rejects_years_outside_bounds():
    # 상한 없으면 큰 값 하나로 DART에 대량 호출이 나가 서버·DART API 키를 묶어버린다.
    client = TestClient(app)
    assert client.post("/financials", json={"company": "삼성전자", "years": 0}).status_code == 422
    assert client.post("/financials", json={"company": "삼성전자", "years": 999999}).status_code == 422


def test_production_ui_and_assets_are_served():
    client = TestClient(app)
    page = client.get("/ui/")
    assert page.status_code == 200
    assert 'id="messages"' in page.text
    assert 'js/api.js' in page.text
    for path in ("css/app.css", "js/api.js", "js/main.js"):
        assert client.get(f"/ui/{path}").status_code == 200
    assert client.get("/ui/missing.html").status_code == 404


def test_ui_does_not_shadow_api_routes():
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}
    assert client.post("/ask", json={}).status_code == 422
