"""KIS 담당 LLM의 도구·입력·후처리 선택. 실제 HTTP 요청이나 후처리 실행은 하지 않는다."""
from __future__ import annotations

import json
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from execution_trace import traced
from llm_client import call_llm
from harness import skill_index, read_skill, read_reference, read_api_spec
from relations import search_relations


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
def plan_kis_task(task, onto, llm, model, reference):
    # [harness] 처음에는 역할과 skill 목차만 제공한다. 상세 문서는 LLM이 도구로 선택한다.
    # [ontology] read_api_spec에서 YAML 명세를 읽고 validate_kis_plan이 최종 선택을 검사한다.
    plan, consulted = choose_plan(task, onto, llm, model, reference)
    validate_kis_plan(plan, task, onto)
    if plan.unsupported or plan.clarifications:
        return {'task_id': task.id, 'agent': 'market', 'status': 'unsupported' if plan.unsupported else 'needs_input',
                'answer': '\n'.join(([plan.unsupported] if plan.unsupported else []) + plan.clarifications),
                'kis_plan': plan.model_dump(mode='json'), 'consulted': consulted}
    # 검증 후에도 조회 결과가 아닌 명세임을 유지. 후속 executor가 calls/postprocessing을 처리해야 한다.
    first = plan.calls[0]
    return {'task_id': task.id, 'agent': 'market', 'status': 'prepared_only', 'entity': task.entity,
            'api': first.api_id, 'params': first.params, 'calls': [c.model_dump() for c in plan.calls],
            'requested_period': task.period.model_dump(mode='json'), 'investor_type': task.investor_type,
            'measure': task.measure, 'postprocessing': [s.model_dump(exclude_none=True) for s in plan.postprocessing],
            'consulted': consulted, 'selection_reason': plan.reason, 'note': 'LLM이 선택한 조회·후처리 계획. 실제 KIS 조회와 후처리는 미실행'}


def choose_plan(task, onto, llm, model, reference):
    def tool(name, description, properties, required):
        return {'name': name, 'description': description, 'input_schema': {
            'type': 'object', 'properties': properties, 'required': required,
            'additionalProperties': False}}
    string = {'type': 'string'}
    tools = [tool('search_relations', '작업 조건으로 ontology의 개념→API→담당 관계 검색',
                  {'intent': {'type': 'object', 'additionalProperties': {
                      'type': 'array', 'items': string}}}, ['intent']),
             tool('read_skill', '선택한 skill 절차 읽기', {'name': string}, ['name']),
             tool('read_reference', 'skill에 등록된 상세 reference 읽기',
                  {'skill': string, 'path': string}, ['skill', 'path']),
             tool('read_api_spec', 'ontology의 API 입력·출력 계약 읽기', {'api_id': string}, ['api_id']),
             {'name': 'submit_kis_plan', 'description': '확인한 API 입력·후처리 계획 제출',
              'input_schema': KisPlan.model_json_schema()}]
    system = reference + '\n' + '\nSkill 목차: ' + json.dumps(skill_index(), ensure_ascii=False)
    messages = [{'role': 'user', 'content': json.dumps({'task': task.model_dump(mode='json')}, ensure_ascii=False)}]
    consulted = {'skills': [], 'references': [], 'apis': [], 'relations': []}
    for _ in range(8):
        response = call_llm(llm, model=model, max_tokens=3500, system=system, tools=tools, messages=messages)
        blocks = [b for b in response.content if b.type == 'tool_use']
        if len(blocks) > 8:
            raise ValueError('한 응답의 도구 호출은 8개 이하로 제한합니다')
        if not blocks:
            raise ValueError('문서 읽기 또는 submit_kis_plan 도구 호출이 필요합니다')
        submissions = [b for b in blocks if b.name == 'submit_kis_plan']
        if submissions:
            if len(blocks) != 1 or not consulted['references']:
                raise ValueError('skill과 reference를 먼저 읽은 뒤 최종 계획만 제출해야 합니다')
            plan = KisPlan.model_validate(submissions[0].input)
            if not consulted['relations']:
                raise ValueError('최종 계획 전에 관계 검색이 필요합니다')
            matches = {m['api_id'] for m in consulted['relations'][-1]['matches']}
            if any(c.api_id not in matches for c in plan.calls):
                raise ValueError('관계 검색에서 지원하지 않는 API입니다')
            if any(c.api_id not in consulted['apis'] for c in plan.calls):
                raise ValueError('읽지 않은 API 명세는 사용할 수 없습니다')
            return plan, consulted
        assistant = [b.model_dump(mode='json', exclude_none=True) if hasattr(b, 'model_dump') else
                     {'type': 'tool_use', 'id': b.id, 'name': b.name, 'input': b.input} for b in blocks]
        messages.append({'role': 'assistant', 'content': assistant})
        results = []
        for block in blocks:
            args = block.input
            if block.name == 'search_relations':
                # LLM이 Task 조건을 누락/변경한 질의로 API 후보를 넓히지 못하게 한다.
                intent = task_intent(task)
                if args['intent'] != intent:
                    raise ValueError('관계 검색 조건은 전달받은 Task 조건과 같아야 합니다')
                data = search_relations(onto, intent, agent=task.agent)
                consulted['relations'].append(data)
            elif block.name == 'read_skill':
                data = read_skill(args['name'])
                consulted['skills'].append(args['name'])
            elif block.name == 'read_reference':
                if args['skill'] not in consulted['skills']:
                    raise ValueError('reference 전에 skill을 읽어야 합니다')
                data = read_reference(args['skill'], args['path'])
                consulted['references'].append(f"{args['skill']}/{args['path']}")
            elif block.name == 'read_api_spec':
                data = read_api_spec(onto, args['api_id'])
                consulted['apis'].append(args['api_id'])
            else:
                raise ValueError('등록되지 않은 harness 도구')
            results.append({'type': 'tool_result', 'tool_use_id': block.id,
                            'content': json.dumps(data, ensure_ascii=False)})
        messages.append({'role': 'user', 'content': results})
    raise ValueError('KIS harness 최대 응답 횟수(8회)를 초과했습니다')


@traced('kis_planner.py · validate_kis_plan')
def validate_kis_plan(plan, task, onto):
    if plan.unsupported or plan.clarifications:
        if plan.calls or plan.postprocessing:
            raise ValueError('보류 계획에는 실행할 호출/후처리를 포함할 수 없습니다')
        return
    if not plan.calls:
        raise ValueError('KIS API 호출 계획이 비어 있습니다')
    intent = task_intent(task)
    if task.target == 'market':
        intent['market'] = [task.entity]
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
        # LLM이 고른 입력을 검증하기 위한 기대값이다. LLM 출력을 뒤에서 덮어쓰지 않는다.
        expected = fill_kis_params(onto, api, intent)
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
    intent = {"target": [task.target], "provides": [task.provides], "action": ["inquire"]}
    intent['time'] = ['period' if task.period.kind == 'range' else 'realtime']
    for key in ('investor_type', 'measure'):
        if getattr(task, key):
            intent[key] = [getattr(task, key)]
    return intent


@traced("kis_planner.py · stock_for")
def stock_for(task, onto):
    # [온톨로지 사용 4] LLM의 코드를 믿지 않고 기존 종목 마스터로 두 식별자를 확정한다.
    return next(s for s in onto.stocks if task.entity.lower() in
                [s['name'].lower(), *s.get('aliases', '').lower().split('|')])


@traced("kis_planner.py · candidates")
def candidates(onto, intent: dict, agent: str | None = None) -> list[tuple[str, int, list[str]]]:
    """기존 호출 형식을 유지하면서 실제 후보 탐색은 관계 그래프로 통일한다."""
    return [(m['api_id'], m['score'], [])
            for m in search_relations(onto, intent, agent)['matches']]


@traced("kis_planner.py · fill_kis_params")
def fill_kis_params(onto, api, intent):
    params = {}
    market = (intent.get("market") or [None])[0]
    for p, spec in api["inputs"].items():
        if "const" in spec:
            params[p] = spec["const"]
        elif "same_as" in spec:
            params[p] = params.get(spec["same_as"])
        elif spec.get("from", "").startswith("markets."):
            params[p] = onto.markets[market]["codes"][spec["from"].split(".")[-1]] if market else None
        elif spec.get("from", "").startswith("master."):
            params[p] = (intent.get(spec["from"].split(".")[1]) or [None])[0]
        elif spec.get("from") == "date":
            params[p] = date.today().strftime("%Y%m%d")
    return params
