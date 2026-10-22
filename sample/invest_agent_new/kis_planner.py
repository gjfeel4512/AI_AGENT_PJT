"""분류된 Task를 ontology로 API·입력·처리 명세로 변환한다. LLM은 호출하지 않는다."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from execution_trace import traced
from relations import search_relations
from master.lookup import MasterIndex
from quote_tools import prepare_quote, quote_intent
from history_tools import prepare_history, history_intent


class ApiCall(BaseModel):
    model_config = ConfigDict(extra='forbid')
    api_id: str
    params: dict[str, str]


class ProcessingStep(BaseModel):
    """임의 Python/SQL을 받지 않고 제한된 선언형 연산만 허용한다."""
    model_config = ConfigDict(extra='forbid')
    operation: Literal['filter', 'sort', 'limit', 'select']
    field: str | None = None
    operator: Literal['eq', 'between'] | None = None
    value: str | int | list[str] | None = None
    direction: Literal['ascending', 'descending'] | None = None
    count: int | None = Field(default=None, ge=1, le=1000)
    fields: list[str] = Field(default_factory=list)

    @model_validator(mode='after')
    def shape(self):
        if self.operation == 'filter' and (not self.field or not self.operator or self.value is None):
            raise ValueError('filter에는 field/operator/value가 필요합니다')
        if self.operation == 'filter' and self.operator == 'between' and (
            not isinstance(self.value, list) or len(self.value) != 2):
            raise ValueError('between에는 시작·종료 값 두 개가 필요합니다')
        if self.operation == 'sort' and (not self.field or not self.direction):
            raise ValueError('sort에는 field/direction이 필요합니다')
        if self.operation == 'limit' and self.count is None:
            raise ValueError('limit에는 count가 필요합니다')
        if self.operation == 'select' and not self.fields:
            raise ValueError('select에는 fields가 필요합니다')
        return self


class KisPlan(BaseModel):
    model_config = ConfigDict(extra='forbid')
    calls: list[ApiCall] = Field(default_factory=list)
    postprocessing: list[ProcessingStep] = Field(default_factory=list)
    reason: str
    clarifications: list[str] = Field(default_factory=list)
    unsupported: str | None = None


@traced('kis_planner.py · plan_kis_task')
def plan_kis_task(task, onto, *, now=None):
    """LLM이 분류한 요청을 Python으로 준비한다. API를 다시 선택하는 모델 왕복은 없다."""
    now = now or datetime.now(ZoneInfo('Asia/Seoul'))
    if task.history:
        return prepare_history(task,onto,now=now)
    if task.quote:
        # [ontology] tags·inputs·outputs와 CSV를 이용해 호출·보완·시간 안내까지 확정한다.
        prepared = prepare_quote(task, onto, now=now)
        if prepared['status'] != 'prepared_only':
            messages = prepared.get('clarifications') or prepared.get('errors') or [
                prepared.get('unsupported', '조회 조건 확인 필요')]
            return prepared | {'answer': '\n'.join(messages)}
        return prepared | {'selection_source': 'ontology_python', 'postprocessing': [],
            'answer': '조회 준비 API: ' + ', '.join(c['api_name'] for c in prepared['calls']) +
                      '\n' + prepared['notice'] + '\n실제 API 가격 조회는 아직 실행하지 않았습니다.'}

    # 기존 업종·수급 요청도 Python이 후보와 입력을 결정한다. 동일 점수 후보는 추측하지 않는다.
    intent = task_intent(task)
    if task.target == 'market':
        intent['market'] = [task.entity]
    elif task.target == 'sector':
        intent['sector_code'] = [MasterIndex(onto.stocks, onto.sectors).resolve(task.entity, 'sector')['sector_code']]
    else:
        intent['stock_code'] = [stock_for(task, onto)['stock_code']]
    matches = candidates(onto, intent, agent=task.agent)
    if not matches:
        return {'task_id': task.id, 'agent': task.agent, 'status': 'unsupported',
                'answer': '분류된 요청을 지원하는 API가 ontology에 없습니다.'}
    top = [m for m in matches if m[1] == matches[0][1]]
    if len(top) != 1:
        return {'task_id': task.id, 'agent': task.agent, 'status': 'needs_input',
                'answer': 'API 후보를 하나로 정할 조건이 부족합니다.',
                'candidate_apis': [m[0] for m in top]}
    api_id = top[0][0]
    api = onto.capabilities[api_id]
    params = fill_kis_params(onto, api, intent, today=now.date())
    if task.period.kind == 'range':
        for key, spec in api['inputs'].items():
            if spec.get('from') == 'date':
                params[key] = task.period.end.strftime('%Y%m%d')
            elif spec.get('same_as') in params:
                params[key] = params[spec['same_as']]
    if any(value is None or value == 'TODO' for value in params.values()):
        return {'task_id': task.id, 'agent': task.agent, 'status': 'configuration_error',
                'answer': '선택한 API의 입력 코드가 ontology에서 미확정입니다.', 'api': api_id}
    steps = []
    if task.period.kind == 'range':
        steps.append(ProcessingStep(operation='filter', field='date', operator='between',
                     value=[task.period.start.isoformat(), task.period.end.isoformat()]))
    if task.investor_type:
        steps.append(ProcessingStep(operation='filter', field='investor_type', operator='eq', value=task.investor_type))
    plan = KisPlan(calls=[ApiCall(api_id=api_id, params=params)], postprocessing=steps,
                   reason='ontology 조건과 CSV 식별자로 Python이 확정한 계획')
    validate_kis_plan(plan, task, onto, now=now)
    return {'task_id': task.id, 'agent': task.agent, 'status': 'prepared_only', 'entity': task.entity,
            'api': api_id, 'params': params, 'calls': [c.model_dump() for c in plan.calls],
            'requested_period': task.period.model_dump(mode='json'),
            'investor_type': task.investor_type, 'measure': task.measure,
            'postprocessing': [step.model_dump(exclude_none=True) for step in steps],
            'selection_source': 'ontology_python',
            'answer': f'조회 준비 API: {api["name"]}\n이 요청의 HTTP 조회는 아직 구현되지 않았습니다.'}


@traced('kis_planner.py · validate_kis_plan')
def validate_kis_plan(plan, task, onto, *, now=None):
    if plan.unsupported or plan.clarifications:
        if plan.calls or plan.postprocessing:
            raise ValueError('보류 계획에는 실행할 호출/후처리를 포함할 수 없습니다')
        return
    if not plan.calls:
        raise ValueError('KIS API 호출 계획이 비어 있습니다')
    if task.quote:
        prepared=prepare_quote(task,onto,now=now)
        # 시간대에 따른 안내는 바뀔 수 있지만 API/입력/출력 커버리지는 동일하게 검사한다.
        expected=[{'api_id':c['api_id'],'params':c['params']} for c in prepared.get('calls',[])]
        if prepared['status']!='prepared_only' or [c.model_dump() for c in plan.calls]!=expected or plan.postprocessing:
            raise ValueError('단일 시세 입력 또는 출력 커버리지 계획 오류')
        return
    intent = task_intent(task)
    if task.target == 'market':
        intent['market'] = [task.entity]
    elif task.target == 'sector':
        intent['sector_code'] = [MasterIndex(onto.stocks, onto.sectors).resolve(task.entity, 'sector')['sector_code']]
    else:
        intent['stock_code'] = [stock_for(task, onto)['stock_code']]
    allowed = {c[0] for c in candidates(onto, intent, agent='market')}
    fields = None
    seen = set()
    for call in plan.calls:
        if call.api_id not in allowed:
            raise ValueError(f'이 작업에 맞지 않는 API: {call.api_id}')
        if call.api_id in seen:
            raise ValueError('같은 API 호출이 중복되었습니다')
        seen.add(call.api_id)
        api = onto.capabilities[call.api_id]
        # Python이 조립한 입력도 카탈로그·기간·식별자 규칙과 대조한다.
        expected = fill_kis_params(onto, api, intent, today=now.date() if now else None)
        if task.period.kind == 'range':
            for key, spec in api['inputs'].items():
                if spec.get('from') == 'date':
                    expected[key] = task.period.end.strftime('%Y%m%d')
                elif spec.get('same_as') in expected:
                    expected[key] = expected[spec['same_as']]
        if any(v is None or v == 'TODO' for v in expected.values()):
            raise ValueError('선택한 API의 입력 코드가 미확정입니다')
        if call.params != expected:
            raise ValueError('API 파라미터가 작업의 기업/기간 또는 카탈로그 입력 명세와 다릅니다')
        current = set(onto.contracts[api['output']]['fields'])
        fields = current if fields is None else fields & current
    previous = -1
    for step in plan.postprocessing:
        order = {'filter': 0, 'sort': 1, 'limit': 2, 'select': 3}[step.operation]
        if order < previous:
            raise ValueError('후처리 순서는 filter→sort→limit→select여야 합니다')
        previous = order
        used = step.fields if step.operation == 'select' else ([step.field] if step.field else [])
        if not set(used) <= fields:
            raise ValueError('출력 계약에 없는 후처리 필드')
    def has_filter(field, operator, value):
        return any(s.operation == 'filter' and s.field == field and s.operator == operator and s.value == value
                   for s in plan.postprocessing)
    if task.period.kind == 'range' and not has_filter('date', 'between',
            [task.period.start.isoformat(), task.period.end.isoformat()]):
        raise ValueError('요청 기간의 date 필터가 필요합니다')
    if task.investor_type and not has_filter('investor_type', 'eq', task.investor_type):
        raise ValueError('요청 투자자 필터가 필요합니다')


@traced("kis_planner.py · task_intent")
def task_intent(task):
    """[온톨로지 사용 3] task 하나만 기존 API 태그 검색 형식으로 변환한다."""
    if task.history:
        return history_intent(task)
    if task.quote:
        return quote_intent(task)
    intent = {"target": [task.target], "provides": [task.provides], "action": ["inquire"]}
    intent['time'] = ['period' if task.period.kind == 'range' else 'realtime']
    for key in ('investor_type', 'measure'):
        if getattr(task, key):
            intent[key] = [getattr(task, key)]
    return intent


@traced("kis_planner.py · stock_for")
def stock_for(task, onto):
    # [온톨로지 사용 4] LLM의 코드를 믿지 않고 기존 종목 마스터로 두 식별자를 확정한다.
    return MasterIndex(onto.stocks, onto.sectors).resolve(task.entity, 'stock')


@traced("kis_planner.py · candidates")
def candidates(onto, intent: dict, agent: str | None = None) -> list[tuple[str, int, list[str]]]:
    """기존 호출 형식을 유지하면서 실제 후보 탐색은 관계 그래프로 통일한다."""
    return [(m['api_id'], m['score'], [])
            for m in search_relations(onto, intent, agent)['matches']]


@traced("kis_planner.py · fill_kis_params")
def fill_kis_params(onto, api, intent, *, today=None):
    params = {}
    market = (intent.get("market") or [None])[0]
    for p, spec in api["inputs"].items():
        if "const" in spec:
            params[p] = spec["const"]
        elif "same_as" in spec:
            params[p] = params.get(spec["same_as"])
        elif spec.get("from", "").startswith("markets."):
            params[p] = onto.markets[market]["codes"][spec["from"].split(".")[-1]] if market else None
        elif spec.get("from") == "quote.venue_code":
            params[p] = api.get("venues", {}).get((intent.get("venue") or ["KRX"])[0])
        elif spec.get("from", "").startswith("master."):
            params[p] = (intent.get(spec["from"].split(".")[1]) or [None])[0]
        elif spec.get("from") == "date":
            params[p] = (today or date.today()).strftime("%Y%m%d")
    return params
