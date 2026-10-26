"""종합 분류: 업무 목차로 서비스와 선행 관계만 결정한다. API 세부 조건은 보지 않는다."""
from datetime import date

from execution_trace import traced
from harness import read_agent
from llm_client import run_tool_agent,tool_definition
from routing_models import RoutePlan,validate_route
from capability_catalog import service_index,check_capability

CAPABILITY_PROPERTIES={key:{'type':'string'} for key in ('product','topic','data_kind','series')}


@traced('planner.py · route_question')
def route_question(question,onto,llm,model,today=None,history=None):
    def validate(plan,consulted):
        validate_route(plan)
        if any(task.service=='api' and task.action=='inquire' for task in plan.tasks) and not any(c['tool']=='check_capability' for c in consulted):
            raise ValueError('API 요청은 check_capability로 지원 범위를 확인하세요')
    # history는 화면이 돌려보낸 {question, answer} 쌍 목록 - 분류 LLM이 "그거"/"재작년"
    # 같은 대용어·생략된 종목/기간을 해석할 때만 참고용으로 쓴다(최근 턴이 가장 관련 있음).
    payload={'question':question,'today':str(today or date.today()),'services':service_index(onto)}
    if history:payload['recent_turns']=history
    plan,consulted=run_tool_agent(llm,model,system=read_agent('supervisor'),
        payload=payload,
        output_model=RoutePlan,submit_name='submit_route',
        tools=[tool_definition('check_capability','ontology에서 API 담당의 지원 후보 존재 확인. 일부 조건만 지정 가능.',CAPABILITY_PROPERTIES)],
        handlers={'check_capability':lambda **query:check_capability(onto,**query)},validate=validate,max_rounds=6)
    return plan
