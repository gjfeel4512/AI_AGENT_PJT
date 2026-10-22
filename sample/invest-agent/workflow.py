"""LangGraph 종합 Agent: 질문 분해 → 의존 작업 배정 → 담당 노드 → 최종 응답.

노드는 순차 실행하며 같은 담당도 여러 task를 처리할 수 있다.
ontology=공통 의미/KIS API 사전, reference=선택된 역할의 처리 지침.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import TypedDict

from langgraph.graph import StateGraph, START, END
from execution_trace import traced
from planner import Plan, Task, split_question, ordered_tasks
from kis_planner import plan_kis_task
from harness import read_agent
from relations import search_relations
from kis_planner import task_intent

ROOT = Path(__file__).resolve().parent


class WorkflowState(TypedDict, total=False):
    question: str
    plan: Plan
    pending: list[Task]
    current: Task | None
    results: dict[str, dict]
    answer: str
    blocked: bool
    relation_routes: dict[str, dict]
    # 향후 다른 담당자가 연결할 재무/보고서 Agent의 요청·결과 슬롯만 남긴다.
    # 현재 그래프는 이 상태를 생성/소비하지 않으며 노드와 실행 코드는 없다.
    financial_state: dict | None
    report_state: dict | None


def build_graph(onto, llm, model, *, today=None, plan_fn=None):
    """테스트에서는 LLM/계획 함수를 주입해 외부 호출 없이 그래프 검증."""
    today = today or date.today()
    plan_fn = plan_fn or split_question

    @traced('workflow.py · supervisor_plan')
    def supervisor_plan(state):
        # [harness] 종합 역할 지침만 읽고 KIS skill/reference는 담당 노드에서 선택한다.
        # [ontology] split_question이 어휘·KIS API로 계획 생성 및 validate_plan 검증.
        plan = plan_fn(state['question'], onto, llm, model, today,
                       reference_index=read_agent('supervisor'))
        return {'plan': plan, 'pending': ordered_tasks(plan), 'results': {},
                'blocked': bool(plan.refusal or plan.clarifications), 'current': None,
                # [관계 검색] 작업별 전체 조건으로 담당/API 후보와 실제 경로를 상태에 보존한다.
                'relation_routes': {t.id: search_relations(onto, task_intent(t), agent=t.agent)
                                    for t in plan.tasks}}

    @traced('workflow.py · supervisor_dispatch')
    def supervisor_dispatch(state):
        if state['blocked'] or not state['pending']:
            return {'current': None}
        # 선행 결과가 모두 수집된 task만 배정한다. 결과 딕셔너리는 task ID별로 보존.
        ready = next((t for t in state['pending'] if set(t.depends_on) <= state['results'].keys()), None)
        if ready is None:
            raise ValueError('실행 가능한 선행 작업이 없습니다')
        return {'current': ready, 'pending': [t for t in state['pending'] if t.id != ready.id]}

    def route(state):
        task = state.get('current')
        return {'market': 'kis_agent'}[task.agent] if task else 'finalize'

    def save(state, result):
        return {'results': {**state['results'], state['current'].id: result}}

    @traced('workflow.py · kis_agent')
    def kis_agent(state):
        reference = read_agent('kis')
        # [reference] 상세 지침이 LLM의 실제 system 입력에 포함된다.
        # [ontology] KIS 카탈로그·종목코드·출력 계약으로 모델이 고른 API/입력/후처리를 검사한다.
        try:
            result = plan_kis_task(state['current'], onto, llm, model, reference)
        except ValueError as exc:
            result = {'task_id': state['current'].id, 'status': 'failed', 'error': str(exc)}
        return save(state, result)



    @traced('workflow.py · supervisor_finalize')
    def finalize(state):
        plan = state['plan']
        if state['blocked']:
            answer = '\n'.join(([plan.refusal] if plan.refusal else []) + plan.clarifications)
        else:
            # 종합 응답은 담당 결과를 빠짐없이 모은다. 조회 준비는 수치 답변과 구분한다.
            parts = []
            for task in plan.tasks:
                r = state['results'][task.id]
                body = r.get('answer') or r.get('error') or '조회 입력 준비 완료. 실제 KIS 조회는 아직 실행하지 않았습니다.'
                parts.append(f'[{task.entity} · {task.agent} · {r["status"]}]\n{body}')
            answer = '\n\n'.join(parts)
        return {'answer': answer}

    builder = StateGraph(WorkflowState)
    for name, fn in [('supervisor_plan', supervisor_plan), ('supervisor_dispatch', supervisor_dispatch),
                     ('kis_agent', kis_agent), ('finalize', finalize)]:
        builder.add_node(name, fn)
    builder.add_edge(START, 'supervisor_plan')
    builder.add_edge('supervisor_plan', 'supervisor_dispatch')
    builder.add_conditional_edges('supervisor_dispatch', route,
        {name: name for name in ('kis_agent', 'finalize')})
    builder.add_edge('kis_agent', 'supervisor_dispatch')
    builder.add_edge('finalize', END)
    return builder.compile()
