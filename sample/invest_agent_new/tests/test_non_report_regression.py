"""Compare original merge workflow against changed workflow with offline data."""
import importlib.util
import json
from datetime import datetime
from pathlib import Path
import subprocess
from types import SimpleNamespace
from zoneinfo import ZoneInfo
import pytest
from workflow import build_graph,ROOT
from routing_models import RoutePlan,ServiceTask
from api_analyzer import ApiAnalysis,ApiIntent
from ontology import load
from quote_executor import execute_quote

NOW=datetime(2026,10,21,10,tzinfo=ZoneInfo('Asia/Seoul'))
BASE='1e7cc85'


def baseline(tmp_path):
    source=subprocess.check_output(['git','show',BASE+':sample/invest_agent_new/workflow.py'],cwd=ROOT,text=True,encoding='utf-8')
    p=tmp_path/'baseline_workflow.py';p.write_text(source,encoding='utf-8')
    spec=importlib.util.spec_from_file_location('original_workflow',p)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module.build_graph


def normalize(value):
    if isinstance(value,dict):return {k:normalize(v) for k,v in value.items() if k not in ('retrieved_at','checked_at')}
    if isinstance(value,list):return [normalize(v) for v in value]
    return value


def run(factory,plan,prior):
    onto=load(ROOT);calls={'api':0,'financial':0,'report':0};received=[]
    def get(*args,**kwargs):
        calls['api']+=1
        return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'rt_cd':'0',
            'output':{'stck_prpr':'70000','prdy_vrss':'1000','prdy_ctrt':'1.45'}})
    def quote(task,prepared):
        return execute_quote(task,onto,prepared,auth=SimpleNamespace(headers=lambda _:{}),session=SimpleNamespace(get=get))
    def financial(task,history):
        calls['financial']+=1;received.append(history)
        return '테스트용 재무 응답: 부채비율 27.4%' if not history else '테스트용 후속 비교 응답'
    def forbidden(*args):
        calls['report']+=1
        raise AssertionError('non-report question must not call report Agent')
    kwargs=dict(route_fn=lambda *a,**kw:plan,analysis_fn=lambda *a,**kw:ApiAnalysis(requests=[ApiIntent(question='현재가',entity='삼성전자')]),
                quote_executor=quote,financial_executor=financial,market_time=NOW,today=NOW.date())
    if factory is build_graph:kwargs['report_executor']=forbidden
    graph=factory(onto,None,'offline',**kwargs)
    nodes=[];last={}
    for kind,chunk in graph.stream({'question':plan.tasks[-1].question,'prior_turns':prior},stream_mode=['updates','values']):
        if kind=='updates':nodes.extend(chunk.keys())
        else:last=chunk
    return last,nodes,calls,received


@pytest.mark.parametrize('name,question,services,prior',[
    ('price','삼성전자 현재가 알려줘',['api'],[]),
    ('financial','삼성전자 부채비율 알려줘',['financial'],[]),
    ('follow_up','재작년이랑 비교하면?',['financial'],[{'question':'삼성전자 작년 부채비율','answer':'이전 테스트 답변'}]),
    ('combined','삼성전자 현재가와 부채비율 알려줘',['api','financial'],[]),
])
def test_non_report_matches_original_merge(tmp_path,name,question,services,prior):
    plan=RoutePlan(tasks=[ServiceTask(id='t'+str(i),question=question,service=service) for i,service in enumerate(services)])
    original,original_nodes,old_calls,old_history=run(baseline(tmp_path),plan,prior)
    current,nodes,calls,history=run(build_graph,plan,prior)
    assert normalize(current['results'])==normalize(original['results'])
    assert normalize(current['collected'])==normalize(original['collected'])
    assert json.loads(current['answer'])==json.loads(original['answer']) or normalize(json.loads(current['answer']))==normalize(json.loads(original['answer']))
    assert calls==old_calls and history==old_history
    assert calls['report']==0 and 'report_execute' not in nodes and nodes==original_nodes
    assert all(v['status'] in ('ok','queried') for v in current['results'].values())
    if prior:assert history==[prior]
    artifact=dict(question=question,case=name,baseline_commit=BASE,
        route=' -> '.join(nodes),calls=calls,baseline_results_match=True,
        results=current['collected']['results'],note='합성 조회값·고정 분류 결과로 실제 그래프와 기존 조회 실행기를 검증. 실시간 가격/실제 AI 분류 검증이 아님.')
    out=Path(__file__).resolve().parents[3]/'docs/non_report_regression_evidence.jsonl'
    with out.open('a',encoding='utf-8') as f:f.write(json.dumps(artifact,ensure_ascii=False,default=str)+'\n')
    print('\nDEMO '+json.dumps(artifact,ensure_ascii=False,default=str))
