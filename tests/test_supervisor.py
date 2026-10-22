"""[DEPRECATED - 삭제 예정] agent/supervisor.py가 주석 처리돼서 이 테스트도 같이 비움.
태원님 Supervisor(sample/invest_agent_new)에 연결하는 쪽으로 방향이 정해짐."""
# from agent.finance_agent import AgentResult
# from agent.supervisor import ask
#
#
# class FakeFinancialAgent:
#     def __init__(self):
#         self.asked = []
#
#     def ask(self, question):
#         self.asked.append(question)
#         return AgentResult(answer=f"재무 Agent 답변: {question}")
#
#
# def test_financial_question_routes_to_financial_agent():
#     agent = FakeFinancialAgent()
#     answer = ask("삼성전자 영업이익률 알려줘", agent=agent)
#     assert answer == "재무 Agent 답변: 삼성전자 영업이익률 알려줘"
#     assert agent.asked == ["삼성전자 영업이익률 알려줘"]
#
#
# def test_non_financial_question_reports_unconnected_agent_instead_of_faking_one():
#     agent = FakeFinancialAgent()
#     answer = ask("삼성전자 외국인 순매수 알려줘", agent=agent)
#     assert "연결돼 있지 않습니다" in answer
#     assert agent.asked == []
