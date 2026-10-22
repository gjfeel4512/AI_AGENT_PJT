"""구조 차이 옵션 C 프로토타입(agent/supervisor.py) - 라우팅 분기 2개만 검증.
재무 Agent만 실제로 연결돼 있고 시세/보고서는 아직 라이브가 아니므로, 둘 다 가짜로
흉내내지 않고 "연결 안 됨"을 그대로 돌려주는지가 핵심 동작이다."""
from agent.finance_agent import AgentResult
from agent.supervisor import ask


class FakeFinancialAgent:
    def __init__(self):
        self.asked = []

    def ask(self, question):
        self.asked.append(question)
        return AgentResult(answer=f"재무 Agent 답변: {question}")


def test_financial_question_routes_to_financial_agent():
    agent = FakeFinancialAgent()
    answer = ask("삼성전자 영업이익률 알려줘", agent=agent)
    assert answer == "재무 Agent 답변: 삼성전자 영업이익률 알려줘"
    assert agent.asked == ["삼성전자 영업이익률 알려줘"]


def test_non_financial_question_reports_unconnected_agent_instead_of_faking_one():
    agent = FakeFinancialAgent()
    answer = ask("삼성전자 외국인 순매수 알려줘", agent=agent)
    assert "연결돼 있지 않습니다" in answer
    assert agent.asked == []
