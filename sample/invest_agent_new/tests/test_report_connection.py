from datetime import date
from types import SimpleNamespace
import requests
from report_client import make_report_executor
from routing_models import ServiceTask, RoutePlan
from workflow import build_graph, ROOT
from ontology import load


class Session:
    def __init__(self, code=201, payload=None, error=None):
        self.calls=[];self.code=code;self.payload=payload;self.error=error
    def post(self,url,**kwargs):
        self.calls.append((url,kwargs))
        if self.error: raise self.error
        return SimpleNamespace(status_code=self.code,json=lambda:self.payload)


def task(): return ServiceTask(id='r1',service='report',question='삼성전자 리포트 생성')
def onto(): return SimpleNamespace(stocks=[{'name':'삼성전자','stock_code':'005930','aliases':'삼전'}])
def state(): return {'results':{},'request_id':'supervisor-request-0001'}


def test_report_route_passes_original_artifact_without_final_llm():
    original={'company_code':'005930','summary':[{'text':'공시 원문 기반 요약'}], 'financial_history':[{'year':2025}]}
    session=Session(payload={'run_id':'run1','publication':{'message':'리포트 생성 완료'},'report':original})
    executor=make_report_executor('http://report:8000',onto(),date(2026,10,22),session=session)
    plan=RoutePlan(tasks=[task()])
    result=build_graph(load(ROOT),None,'unused',route_fn=lambda *a,**kw:plan,
        report_executor=executor).invoke({'question':task().question,**state()})
    assert result['results']['r1']['report']==original
    assert result['answer']=='리포트 생성 완료'
    url,call=session.calls[0]
    assert url=='http://report:8000/integration/reports'
    assert call['json']['company']=='005930' and call['json']['persist_financials'] is False
    assert call['allow_redirects'] is False and len(session.calls)==1
    assert 'report_execute' in build_graph(load(ROOT),None,'unused').get_graph().nodes


def test_timeout_does_not_retry_and_preserves_request_id():
    session=Session(error=requests.ReadTimeout('private URL secret'))
    result=make_report_executor('http://report',onto(),date(2026,10,22),session=session)(task(),state())
    assert result['status']=='unknown' and len(session.calls)==1
    assert result['request_id']==state()['request_id'] and 'secret' not in str(result)


def test_pending_and_error_are_not_treated_as_completed():
    for code,status,payload in [(202,'running',{'run_id':'run1'}),
        (409,'failed',{'detail':{'error_code':'upstream_not_supported'}}),
        (200,'failed',{'unexpected':True})]:
        result=make_report_executor('http://report',onto(),date(2026,10,22),
            session=Session(code,payload))(task(),state())
        assert result['status']==status


def test_missing_config_company_and_paid_request_id_do_not_call_http():
    session=Session()
    assert make_report_executor(None,onto(),date.today(),session=session)(task(),state())['status']=='not_connected'
    missing=ServiceTask(id='r1',service='report',question='그 회사 리포트')
    assert make_report_executor('http://report',onto(),date.today(),session=session)(missing,state())['status']=='needs_input'
    assert make_report_executor('http://report',onto(),date.today(),writer='bedrock',session=session)(task(),{'results':{}})['status']=='needs_input'
    assert session.calls==[]


def test_failed_dependency_is_not_reinterpreted_as_figures():
    t=task();t.depends_on=['f1']
    session=Session()
    s=state();s['results']={'f1':{'status':'failed','answer':'매출 100'}}
    result=make_report_executor('http://report',onto(),date.today(),session=session)(t,s)
    assert result['status']=='needs_input' and session.calls==[]


def test_ask_exposes_report_result_without_startup_network(monkeypatch):
    import api
    from fastapi.testclient import TestClient
    class LLM:
        def __init__(self,*args): pass
        def __enter__(self): return None
        def __exit__(self,*args): pass
    monkeypatch.setattr(api,'BedrockLLM',LLM)
    monkeypatch.setitem(api._state,'onto',load(ROOT))
    monkeypatch.setenv('REPORT_AGENT_URL','http://report')
    monkeypatch.setenv('REPORT_AGENT_WRITER','template')
    monkeypatch.setattr(api,'make_report_executor', lambda *a,**kw:lambda task,state:{
        'status':'ok','answer':'완료','report':{'financial_history':[]},'run_id':'run1'})
    original=api.build_graph
    monkeypatch.setattr(api,'build_graph',lambda *a,**kw: original(*a,route_fn=lambda *a,**kw:RoutePlan(tasks=[task()]),**kw))
    response=TestClient(api.app).post('/ask',json={'question':'삼성전자 리포트 생성','request_id':'request-0001'})
    assert response.status_code==200
    assert response.json()['answer']=='완료'
    assert response.json()['reports'][0]['run_id']=='run1'


def test_structured_financial_dependency_flows_to_report_body():
    block={'task_id':'f1','service':'financial','status':'ok','financials':[]}
    session=Session(payload={'publication':{'message':'완료'},'report':{'sources':[]}})
    t=task();t.depends_on=['f1']
    s=state();s['results']={'f1':{'status':'ok','report_input':block}}
    result=make_report_executor('http://report',onto(),date(2026,10,22),session=session)(t,s)
    assert result['status']=='ok'
    assert session.calls[0][1]['json']['upstream']==[block]


def test_plain_financial_answer_is_marked_unavailable_without_guessing():
    from report_input import prepare_report_dependencies
    t=task();t.depends_on=['f1']
    plan=RoutePlan(tasks=[ServiceTask(id='f1',service='financial',question='실적'),t])
    s={'plan':plan,'results':{'f1':{'status':'ok','answer':'매출 100억원'}}}
    deps=prepare_report_dependencies(t,s,onto(),'005930')
    assert deps['f1']['report_input']['status']=='not_connected'
    assert deps['f1']['report_input']['financials']==[]
    assert 'report_input' not in s['results']['f1']


def test_market_adapter_requires_real_observation_time_and_source():
    from report_input import prepare_report_dependencies
    t=task();t.depends_on=['a1']
    a=ServiceTask(id='a1',service='api',question='현재가')
    value=dict(status='queried',executed_calls=[dict(api_id='quote',params={'FID_INPUT_ISCD':'005930'},
        retrieved_at='2026-10-22T14:00:01+09:00')],response_check={'values':{
            'price':{'api_id':'quote','value':'70000','unit':'원','observed_at':'2026-10-22T14:00:00+09:00'}}})
    o=onto();o.capabilities={'quote':{'path':'/uapi/domestic-stock/v1/quotations/inquire-price'}}
    s={'plan':RoutePlan(tasks=[a,t]),'results':{'a1':{'status':'ok','items':[{'result':value}]}}}
    deps=prepare_report_dependencies(t,s,o,'005930')
    assert deps['a1']['report_input']['market_values'][0]['value']=='70000'
    value['response_check']['values']['price']['observed_at']=None
    deps=prepare_report_dependencies(t,s,o,'005930')
    assert deps['a1']['report_input']['market_values']==[]

def test_mixed_failed_financial_and_successful_report_preserves_report_publication():
    financial=ServiceTask(id='f1',service='financial',question='재무 조회')
    report=task(); report.depends_on=['f1']
    plan=RoutePlan(tasks=[financial,report])
    publication={'status':'limited','kind':'financial_summary','message':'공시 기반 실적 요약 완료'}
    result=build_graph(load(ROOT),None,'unused',route_fn=lambda *a,**kw:plan,
        financial_executor=lambda *a:{'status':'failed','answer':'재무 서버 연결 실패'},
        report_executor=lambda *a:{'status':'ok','answer':publication['message'],
            'publication':publication,'report':{'financial_history':[]}}).invoke(
                {'question':'재무 조회와 리포트',**state()})
    f,r=result['collected']['results']
    assert f['status']=='failed' and 'report_available' not in f
    assert r['status']=='ok' and r['report_available'] is True
    assert r['publication']==publication
    assert r['dependency_statuses']=={'f1':'failed'}

def test_mixed_report_publication_is_rendered_without_llm_reinterpretation(monkeypatch):
    import json
    import answer_writer
    seen=[]
    def call(*args,**kwargs):
        seen.append(json.loads(kwargs['messages'][0]['content']))
        return SimpleNamespace(content=[SimpleNamespace(type='text',text='재무 서버 연결 실패')])
    monkeypatch.setattr(answer_writer,'call_llm',call)
    result=answer_writer.write_answer({'question':'재무와 리포트', 'collected':{
        'results':[{'service':'financial','request':'재무 조회','status':'failed','issue':'연결 실패'},
            {'service':'report','status':'ok','report_available':True,
             'publication':{'status':'limited','message':'공시 실적 요약을 정리했습니다.'}}],
        'notes':[],'clarifications':[],'refusal':None}},None,object(),'unused')
    assert '리포트 생성 완료 · 제한된 결과' in result
    assert '공시 실적 요약을 정리했습니다.' in result
    assert '재무 서버 연결 실패' in result
    assert all(r['service']!='report' for r in seen[0]['results'])
    assert '리포트' not in seen[0]['question']

def test_report_scope_uses_original_question_instead_of_router_expansion():
    t=task();t.question='삼성전자 리포트 생성 (시장 데이터 및 재무제표 종합 분석)'
    session=Session(payload={'publication':{'message':'완료'},'report':{'sources':[]}})
    s={**state(),'question':'삼성전자 리포트 생성'}
    result=make_report_executor('http://report',onto(),date(2026,10,23),session=session)(t,s)
    assert result['status']=='ok'
    assert session.calls[0][1]['json']['prompt']=='삼성전자 리포트 생성'
    assert t.question.endswith('(시장 데이터 및 재무제표 종합 분석)')


def test_explicit_report_scope_in_original_question_is_preserved():
    t=task();t.question='삼성전자 종합 리포트 생성'
    for original in ('삼성전자 실적만 리포트 생성','삼성전자 위험 요인 제외 리포트 생성'):
        session=Session(payload={'publication':{'message':'완료'},'report':{'sources':[]}})
        result=make_report_executor('http://report',onto(),date(2026,10,23),session=session)(
            t,{**state(),'question':original})
        assert result['status']=='ok'
        assert session.calls[0][1]['json']['prompt']==original

def report_master(directory):
    import json
    from master.io_utils import read_csv, write_csv
    master=directory/'master'
    stocks=read_csv(master/'stocks.csv')
    stocks.append({'단축코드':'034730','한글명':'SK','시장':'KOSPI','상장일자':'20091111','그룹코드':'ST'})
    write_csv(master/'stocks.csv',stocks,list(stocks[0]))
    write_csv(master/'stock_aliases.csv',[{'stock_code':'000660','aliases':'하이닉스|sk hynix|닉스'}],
              ['stock_code','aliases'])
    manifest=json.loads((master/'ready.json').read_text())
    manifest['stocks']=len(stocks)
    (master/'ready.json').write_text(json.dumps(manifest))
    return load(ROOT)

def test_real_ontology_resolves_stock_names_without_explicit_report_context(isolated_master_csv):
    from report_client import resolve_report_context
    real=report_master(isolated_master_csv)
    for question in ('sk하이닉스 리포트 생성해주세요','SK 하이닉스 리포트 생성',
                     '하이닉스 리포트 생성','sk hynix 리포트 생성','000660 리포트 생성'):
        code,day=resolve_report_context(ServiceTask(id='r1',service='report',question=question),
                                        real,date(2026,10,23))
        assert code=='000660' and day==date(2026,10,23)
    assert resolve_report_context(task(),real,date(2026,10,23))[0]=='005930'


def test_overlapping_names_do_not_hide_separately_requested_companies(isolated_master_csv):
    import pytest
    from report_client import resolve_report_context
    real=report_master(isolated_master_csv)
    for question in ('SK와 SK하이닉스 리포트 생성','삼성전자와 SK하이닉스 리포트 생성'):
        with pytest.raises(ValueError,match='기업 하나'):
            resolve_report_context(ServiceTask(id='r1',service='report',question=question),
                                   real,date(2026,10,23))


def test_real_hynix_report_boundary_preserves_original_scope_and_company():
    session=Session(payload={'publication':{'message':'완료'},'report':{'sources':[]}})
    question='sk하이닉스 리포트 생성해주세요'
    t=ServiceTask(id='r1',service='report',question=question)
    result=make_report_executor('http://report',load(ROOT),date(2026,10,23),session=session)(
        t,{**state(),'question':question})
    assert result['status']=='ok'
    body=session.calls[0][1]['json']
    assert body['company']=='000660' and body['prompt']==question and body['focus']==[]
