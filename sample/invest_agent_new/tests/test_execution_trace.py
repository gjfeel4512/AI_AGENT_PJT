"""계층별 프롬프트·모델 입출력·오류·실행 경로를 trace에서 구분한다."""
import json
from types import SimpleNamespace
from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from execution_trace import ExecutionTrace,traced
from ontology import load
from workflow import build_graph,ROOT


def block(name,data,id='t'):
    return SimpleNamespace(type='tool_use',id=id,name=name,input=data)


def test_hierarchical_question_flow_trace(tmp_path):
    count={}
    def create(**kwargs):
        first=kwargs.get('tools',[{}])[0].get('name');count[first]=count.get(first,0)+1
        if first=='submit_route':
            if count[first]==1:return SimpleNamespace(content=[block('check_capability',{'topic':'price'})])
            return SimpleNamespace(content=[block('submit_route',{'tasks':[{'id':'a','question':'삼성전자 현재가','service':'api'}]})])
        if first=='submit_api_analysis':
            if count[first]==1:return SimpleNamespace(content=[block('read_reference',{'skill':'kis-single-quote','path':'references/current-price.md'})])
            return SimpleNamespace(content=[block('submit_api_analysis',{'requests':[{'question':'삼성전자 현재가','entity':'삼성전자'}]})])
        return SimpleNamespace(content=[SimpleNamespace(type='text',text='조회 준비 안내')])
    with ExecutionTrace(tmp_path,console=False) as trace:
        state=build_graph(load(ROOT),SimpleNamespace(messages=SimpleNamespace(create=create)),'fake',
                          market_time=datetime(2026,10,21,10,tzinfo=ZoneInfo('Asia/Seoul'))).invoke({'question':'삼성전자 현재가'})
    events=[json.loads(line) for line in trace.path.read_text().splitlines()]
    stages={event['stage'] for event in events if event['event']=='end'}
    for stage in ('planner.py · route_question','api_analyzer.py · analyze_api','workflow.py · candidate_search',
                  'workflow.py · api_prepare','workflow.py · collect_results','answer_writer.py · write_answer'):
        assert stage in stages
    assert state['results']['a']['status']=='prepared_only'
    assert [e['sequence'] for e in events]==list(range(1,len(events)+1))
    assert all('llm' not in e.get('input',{}) for e in events if 'call_llm' in e['stage'])


def test_error_and_secrets(tmp_path,monkeypatch):
    secret='sk-ant-test-private-value';monkeypatch.setenv('ANTHROPIC_API_KEY',secret)
    @traced('failure')
    def fail(payload):raise ValueError(f'실패 {secret}')
    with ExecutionTrace(tmp_path,console=False) as trace:
        with pytest.raises(ValueError):fail({'api_key':secret,'question':secret})
    assert secret not in trace.path.read_text()
    assert json.loads(trace.path.read_text().splitlines()[-1])['event']=='error'
