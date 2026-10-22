"""실제 StateGraph.invoke()로 KIS 작업 배정과 미래 연결 상태 보존을 검사한다."""
import sys
import json
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ontology import load
from planner import Plan
from workflow import build_graph, ROOT
from harness_fake import with_reads


def price(id='p', entity='삼성전자'):
    return dict(id=id, question=f'{entity} 현재가', entity=entity, agent='market', target='stock',
                provides='price', period={'text':'현재','kind':'realtime'})






def fake_kis_response(kw):
    from planner import Task
    task=Task.model_validate(json.loads(kw['messages'][0]['content'])['task'])
    code={'삼성전자':'005930','SK하이닉스':'000660'}[task.entity]
    if task.provides=='price':
        api='kis.inquire_price'
        params={'FID_COND_MRKT_DIV_CODE':'J','FID_INPUT_ISCD':code}
    else:
        api='kis.investor_by_stock_daily'
        params={'FID_COND_MRKT_DIV_CODE':'J','FID_INPUT_ISCD':code,
                'FID_INPUT_DATE_1':task.period.end.strftime('%Y%m%d'),
                'FID_ORG_ADJ_PRC':'','FID_ETC_CLS_CODE':''}
    steps=[]
    if task.period.kind=='range':
        steps.append(dict(operation='filter',field='date',operator='between',
                          value=[task.period.start.isoformat(),task.period.end.isoformat()]))
    if task.investor_type:
        steps.append(dict(operation='filter',field='investor_type',operator='eq',value=task.investor_type))
    return SimpleNamespace(content=[SimpleNamespace(type='tool_use',name='submit_kis_plan',
        input={'calls':[{'api_id':api,'params':params}],
               'postprocessing':steps,'reason':'reference 기반 선택'})])


def graph_for(plan, **kwargs):
    def planner(*args, **kw):
        assert '종합 Agent' in kw['reference_index']
        return plan
    return build_graph(load(ROOT), kwargs.pop('llm',SimpleNamespace(messages=SimpleNamespace(create=with_reads(lambda **kw: fake_kis_response(kw))))), 'fake', plan_fn=planner, **kwargs)


def test_multiple_tasks_same_node():
    graph=graph_for(Plan.model_validate({'tasks':[price(),price('p2','SK하이닉스')]}))
    state=graph.invoke({'question':'두 종목 현재가'})
    assert [r['params']['FID_INPUT_ISCD'] for r in state['results'].values()]==['005930','000660']
    assert '실제 KIS 조회는 아직' in state['answer']
    assert 'kis_agent' in graph.get_graph().nodes
    assert state['relation_routes']['p']['matches'][0]['api_id']=='kis.inquire_price'
    assert state['results']['p']['consulted']['relations'][0]['matches'][0]['agent']=='market'






def test_clarification_goes_straight_to_finalize():
    state=graph_for(Plan(clarifications=['기간을 알려주세요'])).invoke({'question':'재무'})
    assert state['results']=={} and state['answer']=='기간을 알려주세요'










def test_refusal_skips_all_worker_nodes():
    state=graph_for(Plan(refusal='주문 미지원')).invoke({'question':'사줘'})
    assert state['results']=={} and state['blocked']
    assert state['answer']=='주문 미지원'


def test_graph_has_only_kis_worker_and_preserves_future_state():
    graph=graph_for(Plan.model_validate({'tasks':[price()]}))
    nodes=graph.get_graph().nodes
    assert 'kis_agent' in nodes
    assert 'financial_agent' not in nodes and 'report_agent' not in nodes
    future={'request_id':'future'}
    state=graph.invoke({'question':'현재가','financial_state':future,'report_state':None})
    assert state['financial_state']==future and state['report_state'] is None
