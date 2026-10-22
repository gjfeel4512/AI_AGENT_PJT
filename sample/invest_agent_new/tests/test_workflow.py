"""실제 StateGraph로 서비스 분기·세부 분석·실행·전체 결과 수집을 검증한다."""
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo
import json
import requests

from ontology import load
from workflow import build_graph,ROOT
from routing_models import RoutePlan,ServiceTask
from api_analyzer import ApiAnalysis,ApiIntent
from quote_executor import execute_quote

NOW=datetime(2026,10,21,10,tzinfo=ZoneInfo('Asia/Seoul'))


def route_plan():
    return RoutePlan(tasks=[ServiceTask(id='a',question='삼성전자와 SK하이닉스 현재가',service='api')])


def analysis(question,*args,**kwargs):
    return ApiAnalysis(requests=[ApiIntent(question='삼성전자 현재가',entity='삼성전자'),
                                 ApiIntent(question='SK하이닉스 현재가',entity='SK하이닉스')])


def test_multi_entity_api_preparation_uses_python_and_explicit_nodes():
    graph=build_graph(load(ROOT),None,'unused',route_fn=lambda *a,**kw:route_plan(),analysis_fn=analysis,market_time=NOW)
    state=graph.invoke({'question':'삼전닉스 현재가'})
    items=state['results']['a']['items']
    assert [entry['result']['params']['FID_INPUT_ISCD'] for entry in items]==['005930','000660']
    assert all(entry['result']['selection_source']=='ontology_python' for entry in items)
    assert set(graph.get_graph().nodes)>={'api_analyze','candidate_search','api_prepare','api_execute','collect_results','finalize'}
    assert [value['entity'] for value in state['collected']['results']]==['삼성전자','SK하이닉스']


def test_mixed_services_and_failed_dependencies_are_all_collected():
    onto=load(ROOT)
    plan=RoutePlan(tasks=[ServiceTask(id='a',question='삼성전자 현재가',service='api'),
                         ServiceTask(id='f',question='삼성전자 부채비율',service='financial'),
                         ServiceTask(id='r',question='투자 보고서',service='report',depends_on=['a','f'])])
    def get(*args,**kwargs):raise requests.ConnectTimeout('테스트 연결 실패')
    def runner(task,prepared):return execute_quote(task,onto,prepared,
        auth=SimpleNamespace(headers=lambda tr:{}),session=SimpleNamespace(get=get))
    def final(**kwargs):
        data=json.loads(kwargs['messages'][0]['content'])
        assert {row['service'] for row in data['results']}=={'api','financial','report'}
        report=next(row for row in data['results'] if row['service']=='report')
        assert report['status']=='not_connected' and report['dependency_statuses']=={'a':'failed','f':'not_connected'}
        return SimpleNamespace(content=[SimpleNamespace(type='text',text='현재가 조회 실패, 재무·보고서 미연결')])
    state=build_graph(onto,SimpleNamespace(messages=SimpleNamespace(create=final)),'fake',
        route_fn=lambda *a,**kw:plan,analysis_fn=lambda *a,**kw:ApiAnalysis(requests=[ApiIntent(question='현재가',entity='삼성전자')]),
        quote_executor=runner,market_time=NOW).invoke({'question':'현재가와 부채비율로 보고서','financial_state':{'future':1}})
    assert state['answer']=='현재가 조회 실패, 재무·보고서 미연결'
    assert state['financial_state']=={'future':1}
    assert list(state['results'])==['a','f','r']


def test_financial_task_calls_injected_executor_and_reports_ok():
    plan=RoutePlan(tasks=[ServiceTask(id='f',question='삼성전자 부채비율',service='financial')])
    sent=[]
    def executor(task,prior_turns):
        sent.append((task.question,prior_turns))
        return '삼성전자의 부채비율은 27.4%입니다.'
    state=build_graph(load(ROOT),None,'fake',route_fn=lambda *a,**kw:plan,
        financial_executor=executor).invoke({'question':'부채비율'})
    assert sent==[('삼성전자 부채비율',[])]
    assert state['results']['f']=={'status':'ok','answer':'삼성전자의 부채비율은 27.4%입니다.'}


def test_financial_task_passes_prior_turns_to_executor():
    plan=RoutePlan(tasks=[ServiceTask(id='f',question='재작년이랑 비교하면?',service='financial')])
    received=[]
    def executor(task,prior_turns):received.append(prior_turns);return '비교 결과'
    prior=[{'question':'삼성전자 작년 영업이익률','answer':'13.07%입니다.'}]
    state=build_graph(load(ROOT),None,'fake',route_fn=lambda *a,**kw:plan,
        financial_executor=executor).invoke({'question':'재작년이랑 비교하면?','prior_turns':prior})
    assert received==[prior]


def test_financial_task_reports_failed_when_executor_raises():
    plan=RoutePlan(tasks=[ServiceTask(id='f',question='삼성전자 부채비율',service='financial')])
    def executor(task,prior_turns):raise requests.ConnectTimeout('재무 Agent 연결 실패')
    state=build_graph(load(ROOT),None,'fake',route_fn=lambda *a,**kw:plan,
        financial_executor=executor).invoke({'question':'부채비율'})
    assert state['results']['f']['status']=='failed'
    assert '재무 Agent 호출 실패' in state['results']['f']['answer']


def test_successful_query_continues_when_other_api_request_is_ambiguous():
    onto=load(ROOT);sent=[]
    def get(*args,**kwargs):
        sent.append(kwargs['params']['FID_INPUT_ISCD'])
        return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'rt_cd':'0','output':{
            'stck_prpr':'221000','prdy_vrss':'1000','prdy_ctrt':'0.45'}})
    def runner(task,prepared):return execute_quote(task,onto,prepared,
        auth=SimpleNamespace(headers=lambda tr:{}),session=SimpleNamespace(get=get))
    state=build_graph(onto,None,'fake',route_fn=lambda *a,**kw:RoutePlan(tasks=[ServiceTask(id='a',question='조회',service='api')]),
        analysis_fn=lambda *a,**kw:ApiAnalysis(requests=[ApiIntent(question='현재가',entity='삼성전자'),
                                                       ApiIntent(question='현재가',entity='미확정기업')]),
        quote_executor=runner,market_time=NOW).invoke({'question':'두 종목 현재가'})
    assert sent==['005930'] and state['results']['a']['status']=='partial'
    assert any(row['status']=='queried' for row in state['collected']['results'])
    assert any(row['status']=='needs_input' for row in state['collected']['results'])


def test_api_process_is_unconnected_and_does_not_call_analyzer():
    def never(*args,**kwargs):raise AssertionError('업무처리에서 API 분석 호출 금지')
    plan=RoutePlan(tasks=[ServiceTask(id='o',question='주식 매수',service='api',action='process')])
    state=build_graph(load(ROOT),None,'fake',route_fn=lambda *a,**kw:plan,analysis_fn=never).invoke({'question':'매수'})
    assert state['results']['o']['status']=='not_connected'


def test_global_question_does_not_drop_other_explicit_tasks():
    plan=RoutePlan(tasks=[ServiceTask(id='f',question='재무제표',service='financial')],clarifications=['어느 보고서인가요?'])
    state=build_graph(load(ROOT),None,'fake',route_fn=lambda *a,**kw:plan).invoke({'question':'재무와 보고서'})
    assert 'f' in state['results'] and state['collected']['clarifications']==['어느 보고서인가요?']


def test_separate_models_are_used_at_router_analyzer_and_answer():
    used={}
    def router(question,onto,llm,model,**kwargs):used['router']=model;return route_plan()
    def analyze(question,onto,llm,model,**kwargs):used['api_analyzer']=model;return ApiAnalysis(unsupported='미지원')
    def final(**kwargs):used['answer']=kwargs['model'];return SimpleNamespace(content=[SimpleNamespace(type='text',text='미지원 안내')])
    build_graph(load(ROOT),SimpleNamespace(messages=SimpleNamespace(create=final)),'default',route_fn=router,analysis_fn=analyze,
                models={'router':'r-model','api_analyzer':'a-model','answer':'w-model'}).invoke({'question':'조회'})
    assert used=={'router':'r-model','api_analyzer':'a-model','answer':'w-model'}


def test_end_to_end_history_finance_report_with_independent_model_contexts():
    """실제 세 LLM 역할·선택 reference·두 GET·미연결 담당·최종 수집을 한 그래프로 실행."""
    from history_executor import execute_history
    onto=load(ROOT);stages={};sent=[]
    def tool(name,data,id):return SimpleNamespace(type='tool_use',id=id,name=name,input=data)
    def create(**kwargs):
        name=kwargs.get('tools',[{}])[0].get('name','answer')
        stages[name]=stages.get(name,0)+1
        if name=='submit_route':
            assert kwargs['model']=='route-model'
            if stages[name]==1:return SimpleNamespace(content=[tool('check_capability',{'topic':'price','data_kind':'history'},'cap')])
            return SimpleNamespace(content=[tool('submit_route',{'tasks':[
                {'id':'a','question':'삼성전자 2026-10-15부터 2026-10-21까지 일별 종가와 외국인 순매수금액을 한 표로','service':'api'},
                {'id':'f','question':'삼성전자 부채비율','service':'financial'},
                {'id':'r','question':'자료를 기반으로 보고서','service':'report','depends_on':['a','f']}]},'route')])
        if name=='submit_api_analysis':
            assert kwargs['model']=='api-model'
            first=json.loads(kwargs['messages'][0]['content'])
            assert 'services' not in first and 'reference_index' in first
            if stages[name]==1:return SimpleNamespace(content=[
                tool('read_reference',{'skill':'kis-history','path':'references/range-rules.md'},'range'),
                tool('read_reference',{'skill':'kis-history','path':'references/data-types.md'},'types')])
            return SimpleNamespace(content=[tool('submit_api_analysis',{'requests':[
                {'question':'일별 종가','entity':'삼성전자','topic':'price','data_kind':'history','series':'day',
                 'start_date':'2026-10-15','end_date':'2026-10-21','requested_fields':['close']},
                {'question':'일별 외국인 순매수금액','entity':'삼성전자','topic':'investor_flow','data_kind':'history','series':'day',
                 'start_date':'2026-10-15','end_date':'2026-10-21','requested_fields':['foreign_net_buy_amount'],
                 'investor_types':['foreign']}]},'analysis')])
        assert kwargs['model']=='answer-model'
        payload=json.loads(kwargs['messages'][0]['content']);rows=payload['results']
        assert len(rows)==4
        assert rows[0]['history']['rows'][0]['close']=='221000'
        assert rows[1]['history']['rows'][0]['foreign_net_buy_amount']=='1200'
        assert rows[1]['history']['columns']['foreign_net_buy_amount']['unit']=='백만원'
        assert rows[2]['status']==rows[3]['status']=='not_connected'
        return SimpleNamespace(content=[SimpleNamespace(type='text',text='조회 결과 표와 미연결 안내')])
    def get(url,**kwargs):
        sent.append((url,kwargs['params']))
        row={'stck_bsop_date':'20261020','stck_clpr':'221000'} if url.endswith('inquire-daily-itemchartprice') else {
            'stck_bsop_date':'20261020','frgn_ntby_tr_pbmn':'1200'}
        return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'rt_cd':'0','output2':[row]},headers={})
    def runner(task,prepared):
        return execute_history(task,onto,prepared,auth=SimpleNamespace(headers=lambda *a:{}),
                               session=SimpleNamespace(get=get),pause=0,now=NOW)
    state=build_graph(onto,SimpleNamespace(messages=SimpleNamespace(create=create)),'default',history_executor=runner,
        market_time=NOW,models={'router':'route-model','api_analyzer':'api-model','answer':'answer-model'}).invoke({
            'question':'일별 주가와 외국인 수급·부채비율로 보고서'})
    assert len(sent)==2 and state['answer']=='조회 결과 표와 미연결 안내'
    assert all(params['FID_INPUT_ISCD']=='005930' for _,params in sent)
