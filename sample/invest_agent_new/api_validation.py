"""내부 API 작업의 분류·CSV·의존 관계 검사."""
from execution_trace import traced
from master.lookup import MasterIndex
from relations import search_relations
from kis_planner import task_intent
from routing_models import order_tasks

@traced('api_validation.py · normalize_api_tasks')
def normalize_api_tasks(plan, onto):
    """고정 분류는 Python이 설정한다. 원문 별칭을 다시 매칭하거나 LLM 계획을 복원하지 않는다."""
    for task in plan.tasks:
        if task.quote:
            task.period.kind='realtime'
        if task.history:
            if task.investor_type and not task.history.investor_types:
                task.history.investor_types=[task.investor_type]
            task.provides={'price':'price','investor':'investor_flow','nav':'nav','program':'program_flow',
                           'foreign_broker':'foreign_broker_flow','member':'member_flow','credit':'credit_balance'}[task.history.data_type]


@traced("api_validation.py · validate_plan")
def validate_plan(plan, onto):
    """[온톨로지 사용 2] LLM이 만든 ID/값/의존 관계를 실행 전에 검사한다."""
    normalize_api_tasks(plan, onto)
    if not plan.tasks and not plan.refusal and not plan.clarifications:
        raise ValueError("작업도 확인 질문도 없는 빈 계획입니다")
    ids = [t.id for t in plan.tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("중복 task ID")
    by_id = {t.id: t for t in plan.tasks}
    for t in plan.tasks:
        if t.history and t.target!='stock':
            raise ValueError('history는 현재 개별 종목 대상만 지원합니다.')
        for axis, value in (("target", t.target), ("provides", t.provides),
                            ("investor_type", t.investor_type), ("measure", t.measure)):
            if value is not None and value not in onto.axes[axis]["values"]:
                raise ValueError(f"{t.id}: 허용되지 않은 {axis}={value}")
        if t.target == "market":
            if t.entity not in onto.markets:
                raise ValueError(f"{t.id}: 미등록 시장 {t.entity}")
        elif t.target in ('stock', 'sector'):
            if t.quote is None and t.history is None:
                MasterIndex(onto.stocks, onto.sectors).resolve(t.entity, t.target)
        else:
            raise ValueError(f'{t.id}: 지원하지 않는 조회 대상')
        if t.agent not in onto.agents:
            raise ValueError(f"{t.id}: 미등록 Agent")
        if t.agent == "market":
            if t.history is None and t.period.kind not in ("realtime", "range"):
                raise ValueError(f"{t.id}: 시세 작업의 지표/기간 형식 오류")
            if t.quote is None and t.history is None and not search_relations(onto, task_intent(t), agent=t.agent)["matches"]:
                raise ValueError(f"{t.id}: 이 요청을 지원하는 시세 API 없음")
        for dep in t.depends_on:
            if dep not in by_id or dep == t.id:
                raise ValueError(f"{t.id}: 잘못된 선행 작업 {dep}")
    order_tasks(plan.tasks)  # 순환 의존도 실행 전에 차단


