"""[DEPRECATED - 삭제 예정] 구조 차이 옵션 C 프로토타입이었음.

태원님의 실제 팀 Supervisor(sample/invest_agent_new/workflow.py)에 연결해서 테스트하는
쪽으로 방향이 정해져서, 이 파일은 더 이상 안 씀 - 그냥 샘플/프로토타입이었을 뿐이고
실제 팀 통합 경로가 아니라서 정리 대상. 당장 지우지 않고 주석으로만 남겨둠(참고용).
테스트(tests/test_supervisor.py)도 같이 주석 처리해둠.
"""
# from __future__ import annotations
#
# from typing import Optional, TypedDict
#
# from langgraph.graph import END, StateGraph
#
# from agent.finance_agent import FinancialAgent
#
# # 재무 Agent(agent/README.md)가 다루는 개념의 표면적인 키워드 매칭. vocabulary.yaml 같은
# # 정식 온톨로지가 아니라, "재무 Agent로 보낼지 말지"만 가르는 가장 작은 규칙 - 온톨로지
# # 기반 라우팅 자체는 agent/docs/term_dictionary_design.md Option B/팀 논의 대상.
# _FINANCIAL_KEYWORDS = (
#     "매출", "영업이익", "순이익", "재무", "부채", "자본", "이익률", "roe", "roa",
#     "재무제표", "이상치", "지표", "유동비율", "성장률",
# )
#
#
# class SupervisorState(TypedDict):
#     question: str
#     target_agent: Optional[str]
#     answer: Optional[str]
#
#
# def _route(state: SupervisorState) -> SupervisorState:
#     hit = any(keyword in state["question"].lower() for keyword in _FINANCIAL_KEYWORDS)
#     return {**state, "target_agent": "financial" if hit else "unconnected"}
#
#
# def _call_financial(state: SupervisorState, agent: FinancialAgent) -> SupervisorState:
#     result = agent.ask(state["question"])
#     return {**state, "answer": result.answer}
#
#
# def _unconnected(state: SupervisorState) -> SupervisorState:
#     return {**state, "answer": "시세/보고서 Agent는 아직 라이브 엔드포인트가 없어 Supervisor에 연결돼 있지 않습니다."}
#
#
# def build_graph(agent: Optional[FinancialAgent] = None):
#     agent = agent or FinancialAgent()
#     graph = StateGraph(SupervisorState)
#     graph.add_node("route", _route)
#     graph.add_node("financial", lambda state: _call_financial(state, agent))
#     graph.add_node("unconnected", _unconnected)
#     graph.set_entry_point("route")
#     graph.add_conditional_edges("route", lambda state: state["target_agent"],
#                                 {"financial": "financial", "unconnected": "unconnected"})
#     graph.add_edge("financial", END)
#     graph.add_edge("unconnected", END)
#     return graph.compile()
#
#
# def ask(question: str, agent: Optional[FinancialAgent] = None) -> str:
#     graph = build_graph(agent)
#     result = graph.invoke({"question": question, "target_agent": None, "answer": None})
#     return result["answer"]
#
#
# if __name__ == "__main__":
#     import sys
#
#     from agent.env import load_env
#
#     load_env()  # cli.py/api.py와 동일 - 안 부르면 LLM_PROVIDER 등 .env 설정이 무시됨
#     print(ask(" ".join(sys.argv[1:]) or "삼성전자 영업이익률 알려줘"))
