"""종합 분류는 담당·작업 원문·선행 관계만 제출한다. API 세부 분류는 별도 모델이다."""
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field


class ServiceTask(BaseModel):
    model_config=ConfigDict(extra='forbid')
    id: str
    question: str
    service: Literal['api','financial','report']
    action: Literal['inquire','process']='inquire'
    depends_on: list[str]=Field(default_factory=list)


class RoutePlan(BaseModel):
    model_config=ConfigDict(extra='forbid')
    tasks: list[ServiceTask]=Field(default_factory=list)
    clarifications: list[str]=Field(default_factory=list)
    refusal: str|None=None
    notes: list[str]=Field(default_factory=list)


def order_tasks(tasks):
    ids=[task.id for task in tasks]
    if len(ids)!=len(set(ids)):raise ValueError('중복 task ID')
    known=set(ids)
    for task in tasks:
        if any(dep not in known or dep==task.id for dep in task.depends_on):
            raise ValueError('잘못된 선행 작업 ID')
    pending=list(tasks);done=set();result=[]
    while pending:
        ready=[task for task in pending if set(task.depends_on)<=done]
        if not ready:raise ValueError('선행 작업이 순환합니다')
        for task in ready:
            result.append(task);done.add(task.id);pending.remove(task)
    return result


def validate_route(plan):
    if not plan.tasks and not plan.clarifications and not plan.refusal:
        raise ValueError('작업도 확인 질문도 없는 빈 계획입니다')
    order_tasks(plan.tasks)
