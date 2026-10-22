"""구조 차이 옵션 C(agent/docs/architecture_options.md) 프로토타입.

Option B(전부 한 pod에 LangGraph 서브그래프로 흡수)는 안 하고, 라우팅만 담당하는
얇은 그래프를 두고 각 Agent는 지금처럼 독립 서비스로 남긴다 - Supervisor가 "이 질문은
누구한테 보낼지"만 정하고, 실제 호출은 그 Agent의 기존 경로(재무는 FinancialAgent/HTTP)
그대로 쓴다.

지금 실제로 호출할 수 있는 건 재무 Agent뿐이다 - 시세 Agent는 sample/invest-agent/
프로토타입만 있고 라이브 엔드포인트가 없고, 보고서 Agent(codex/add-ai-report-agent)도
이 브랜치에서 호출할 공개 주소가 없다. 그래서 라우팅은 "재무 질문인가 아닌가"만
판단하고, 아니면 아직 연결 안 된 Agent라는 걸 그대로 알려준다 - 가짜로 다른 Agent를
흉내내지 않는다. 다른 Agent가 라이브로 뜨면 _route의 분기와 그 Agent를 부르는 노드만
추가하면 된다(Supervisor 쪽 변경만, 재무 Agent 코드는 안 건드림).
"""
from __future__ import annotations

from typing import Optional, TypedDict

from langgraph.graph import END, StateGraph

from agent.finance_agent import FinancialAgent

# 재무 Agent(agent/README.md)가 다루는 개념의 표면적인 키워드 매칭. vocabulary.yaml 같은
# 정식 온톨로지가 아니라, "재무 Agent로 보낼지 말지"만 가르는 가장 작은 규칙 - 온톨로지
# 기반 라우팅 자체는 agent/docs/term_dictionary_design.md Option B/팀 논의 대상.
_FINANCIAL_KEYWORDS = (
    "매출", "영업이익", "순이익", "재무", "부채", "자본", "이익률", "roe", "roa",
    "재무제표", "이상치", "지표", "유동비율", "성장률",
)


class SupervisorState(TypedDict):
    question: str
    target_agent: Optional[str]
    answer: Optional[str]


def _route(state: SupervisorState) -> SupervisorState:
    hit = any(keyword in state["question"].lower() for keyword in _FINANCIAL_KEYWORDS)
    return {**state, "target_agent": "financial" if hit else "unconnected"}


def _call_financial(state: SupervisorState, agent: FinancialAgent) -> SupervisorState:
    result = agent.ask(state["question"])
    return {**state, "answer": result.answer}


def _unconnected(state: SupervisorState) -> SupervisorState:
    return {**state, "answer": "시세/보고서 Agent는 아직 라이브 엔드포인트가 없어 Supervisor에 연결돼 있지 않습니다."}


def build_graph(agent: Optional[FinancialAgent] = None):
    agent = agent or FinancialAgent()
    graph = StateGraph(SupervisorState)
    graph.add_node("route", _route)
    graph.add_node("financial", lambda state: _call_financial(state, agent))
    graph.add_node("unconnected", _unconnected)
    graph.set_entry_point("route")
    graph.add_conditional_edges("route", lambda state: state["target_agent"],
                                {"financial": "financial", "unconnected": "unconnected"})
    graph.add_edge("financial", END)
    graph.add_edge("unconnected", END)
    return graph.compile()


def ask(question: str, agent: Optional[FinancialAgent] = None) -> str:
    graph = build_graph(agent)
    result = graph.invoke({"question": question, "target_agent": None, "answer": None})
    return result["answer"]


if __name__ == "__main__":
    import sys

    print(ask(" ".join(sys.argv[1:]) or "삼성전자 영업이익률 알려줘"))
