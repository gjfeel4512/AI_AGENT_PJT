"""LangGraph: 서비스 분류 → API 의미 분석 → 후보/입력/출력 검토 → 실행 → 전체 수집 → 답변."""
from datetime import date
from pathlib import Path
from typing import TypedDict
import requests

from langgraph.graph import StateGraph,START,END
from execution_trace import traced
from planner import route_question
from routing_models import RoutePlan,ServiceTask,order_tasks
from api_analyzer import analyze_api,materialize_request
from kis_planner import plan_kis_task,task_intent
from relations import search_relations
from result_collector import collect_results
from answer_writer import write_answer

ROOT=Path(__file__).resolve().parent


class WorkflowState(TypedDict,total=False):
    question: str
    plan: RoutePlan
    pending: list[ServiceTask]
    current: ServiceTask|None
    results: dict
    relation_routes: dict
    api_analysis: object
    api_tasks: list
    api_items: list
    api_error: str|None
    api_issues: list[str]
    collected: dict
    answer: str
    blocked: bool
    financial_state: dict|None
    report_state: dict|None
    report_context: dict
    request_id: str
    # 화면이 이전 턴들을 돌려보내면 대화에 이어서 답한다(생략하면 새 대화). 간단한
    # {question, answer} 쌍 목록 - 재무 Agent의 Anthropic 메시지 블록 형식과는 별개로,
    # Supervisor 경계에서는 가볍게 들고 다니다가 필요한 곳(라우팅 LLM, 재무 Agent 호출)
    # 에서 각자 필요한 형식으로 변환한다.
    prior_turns: list[dict]


def build_graph(onto,llm,model,*,today=None,route_fn=None,analysis_fn=None,quote_executor=None,
                history_executor=None,financial_executor=None,report_executor=None,market_time=None,models=None):
    today=today or date.today();models=models or {}
    route_fn=route_fn or route_question;analysis_fn=analysis_fn or analyze_api

    @traced('workflow.py · supervisor_plan')
    def supervisor_plan(state):
        plan=route_fn(state['question'],onto,llm,models.get('router',model),today=today,
                      history=state.get('prior_turns') or [])
        return {'plan':plan,'pending':order_tasks(plan.tasks),'current':None,'results':{},
                'relation_routes':{},'blocked':bool(plan.refusal)}

    @traced('workflow.py · supervisor_dispatch')
    def supervisor_dispatch(state):
        if state['blocked'] or not state['pending']:return {'current':None}
        ready=next((task for task in state['pending'] if set(task.depends_on)<=state['results'].keys()),None)
        if ready is None:raise ValueError('실행 가능한 선행 작업이 없습니다')
        return {'current':ready,'pending':[task for task in state['pending'] if task.id!=ready.id],
                'api_analysis':None,'api_tasks':[],'api_items':[],'api_error':None,'api_issues':[]}

    def route(state):
        task=state.get('current')
        if task is None:return 'collect_results'
        if task.service=='api' and task.action=='inquire':return 'api_analyze'
        if task.service=='financial':return 'financial_execute'
        if task.service=='report':return 'report_execute'
        return 'unavailable'

    @traced('workflow.py · api_analyze')
    def api_analyze(state):
        try:
            analysis=analysis_fn(state['current'].question,onto,llm,models.get('api_analyzer',model),today=today)
            return {'api_analysis':analysis}
        except ValueError as exc:
            return {'api_error':str(exc)}

    @traced('workflow.py · candidate_search')
    def candidate_search(state):
        analysis=state.get('api_analysis')
        if analysis is None:return {'api_tasks':[]}
        tasks=[];issues=[];routes=dict(state['relation_routes'])
        for number,intent in enumerate(analysis.requests,1):
            try:
                task=materialize_request(intent,onto,f'{state["current"].id}:{number}')
                tasks.append(task)
                # [ontology] 의미 분류가 끝난 뒤에만 실제 API 후보·관계 경로를 검색한다.
                routes[task.id]=search_relations(onto,task_intent(task),agent='market')
            except ValueError as exc:
                issues.append(f'{intent.entity}: {exc}')
        return {'api_tasks':tasks,'api_issues':issues,'relation_routes':routes}

    @traced('workflow.py · api_prepare')
    def api_prepare(state):
        items=[]
        for task in state['api_tasks']:
            try:
                result=plan_kis_task(task,onto,now=market_time)
                if market_time is not None:result['test_market_time']=market_time.isoformat()
            except ValueError as exc:
                result={'status':'needs_input','error':str(exc)}
            items.append({'task':task,'result':result})
        return {'api_items':items}

    @traced('workflow.py · api_execute')
    def api_execute(state):
        items=[]
        for entry in state['api_items']:
            task=entry['task'];result=entry['result']
            if result['status']=='prepared_only':
                runner=quote_executor if task.quote else history_executor if task.history else None
                if runner:
                    try:result=runner(task,result)
                    except (ValueError,requests.RequestException) as exc:
                        result={'status':'failed','error':str(exc)}
            items.append({'task':task,'result':result})
        return {'api_items':items}

    @traced('workflow.py · record_api_result')
    def record_api_result(state):
        analysis=state.get('api_analysis');items=state.get('api_items',[])
        questions=[*state.get('api_issues',[]),*(analysis.clarifications if analysis else [])]
        statuses={entry['result']['status'] for entry in items}
        if state.get('api_error'):status='failed'
        elif items:
            status=next(iter(statuses)) if len(statuses)==1 and not questions and not analysis.unsupported else 'partial'
        else:status='needs_input' if questions else 'unsupported'
        result={'status':status,'items':items,'notes':analysis.notes if analysis else [],
                'clarifications':questions,'unsupported':analysis.unsupported if analysis else None,
                'error':state.get('api_error')}
        if not items and not questions and not result['unsupported'] and not result['error']:
            result['answer']='실행할 API 요청이 없습니다.'
        return {'results':{**state['results'],state['current'].id:result}}

    @traced('workflow.py · financial_execute')
    def financial_execute(state):
        task=state['current']
        if financial_executor is None:
            # 실행기를 안 넘기면(대부분의 테스트, 또는 호출부에서 의도적으로 뺀 경우) 예전처럼
            # 미연결로 남긴다 - api_execute가 quote_executor/history_executor 없을 때 실행을
            # 건너뛰는 것과 같은 패턴.
            result={'status':'not_connected','answer':'재무제표 담당은 아직 연결되지 않았습니다.',
                    'dependency_statuses':{dep:state['results'][dep]['status'] for dep in task.depends_on}}
        else:
            try:
                value=financial_executor(task,state.get('prior_turns') or [])
                result=value if isinstance(value,dict) else {'status':'ok','answer':value}
            except requests.RequestException as exc:
                result={'status':'failed','answer':f'재무 Agent 호출 실패: {exc}'}
        return {'results':{**state['results'],task.id:result}}

    @traced('workflow.py · report_execute')
    def report_execute(state):
        task=state['current']
        if report_executor is None:
            result={'status':'not_connected','answer':'보고서 담당은 아직 연결되지 않았습니다.'}
        else:
            try:
                result=report_executor(task,state)
            except requests.RequestException:
                result={'status':'failed','answer':'리포트 서비스 호출에 실패했습니다.'}
        result={**result,'dependency_statuses':{dep:state['results'][dep]['status'] for dep in task.depends_on}}
        return {'results':{**state['results'],task.id:result}}

    @traced('workflow.py · unavailable')
    def unavailable(state):
        task=state['current']
        message={'report':'보고서 담당은 아직 연결되지 않았습니다.',
                 'api':'API 업무처리는 아직 연결되지 않았습니다. 현재는 조회만 지원합니다.'}[task.service]
        result={'status':'not_connected','answer':message,
                'dependency_statuses':{dep:state['results'][dep]['status'] for dep in task.depends_on}}
        return {'results':{**state['results'],task.id:result}}

    @traced('workflow.py · collect_results')
    def collect(state):
        return {'collected':collect_results(state['plan'],state['results'],onto)}

    @traced('workflow.py · supervisor_finalize')
    def finalize(state):
        report_results=[state['results'][t.id] for t in state['plan'].tasks if t.service=='report']
        if report_results and all(t.service=='report' for t in state['plan'].tasks):
            return {'answer':'\n'.join(r.get('answer','') for r in report_results)}
        return {'answer':write_answer(state,onto,llm,models.get('answer',model))}

    builder=StateGraph(WorkflowState)
    nodes={'supervisor_plan':supervisor_plan,'supervisor_dispatch':supervisor_dispatch,
           'api_analyze':api_analyze,'candidate_search':candidate_search,'api_prepare':api_prepare,
           'api_execute':api_execute,'record_api_result':record_api_result,
           'financial_execute':financial_execute,'report_execute':report_execute,'unavailable':unavailable,
           'collect_results':collect,'finalize':finalize}
    for name,fn in nodes.items():builder.add_node(name,fn)
    builder.add_edge(START,'supervisor_plan');builder.add_edge('supervisor_plan','supervisor_dispatch')
    builder.add_conditional_edges('supervisor_dispatch',route,
        {name:name for name in ('api_analyze','financial_execute','report_execute','unavailable','collect_results')})
    for source,target in zip(['api_analyze','candidate_search','api_prepare','api_execute'],
                             ['candidate_search','api_prepare','api_execute','record_api_result']):
        builder.add_edge(source,target)
    builder.add_edge('record_api_result','supervisor_dispatch')
    builder.add_edge('report_execute','supervisor_dispatch')
    builder.add_edge('financial_execute','supervisor_dispatch');builder.add_edge('unavailable','supervisor_dispatch')
    builder.add_edge('collect_results','finalize');builder.add_edge('finalize',END)
    return builder.compile()
