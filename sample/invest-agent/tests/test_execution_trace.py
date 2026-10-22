"""추적이 실제 입출력·오류·의존 관계를 보존하고 비밀 값을 기록하지 않는지 검사."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from execution_trace import ExecutionTrace, traced
from ontology import load
from planner import Plan
from workflow import build_graph
from harness_fake import with_reads


def read(trace):
    return [json.loads(line) for line in trace.path.read_text().splitlines()]


def test_question_flow_trace(tmp_path):
    task = dict(id='a', question='삼성전자 현재가', agent='market', entity='삼성전자',
                target='stock', provides='price', period={'kind':'realtime', 'text':'현재'})
    def create(**kw):
        name='submit_plan' if kw['tools'][0]['name']=='submit_plan' else 'submit_kis_plan'
        data={'tasks':[task]} if name=='submit_plan' else {
            'calls':[{'api_id':'kis.inquire_price','params':{
                'FID_COND_MRKT_DIV_CODE':'J','FID_INPUT_ISCD':'005930'}}],
            'postprocessing':[], 'reason':'현재가 조회'}
        return SimpleNamespace(content=[SimpleNamespace(type='tool_use',name=name,input=data)])
    llm=SimpleNamespace(messages=SimpleNamespace(create=with_reads(create)))
    root=Path(__file__).resolve().parents[1]
    with ExecutionTrace(tmp_path, console=False) as trace:
        onto=load(root)
        state=build_graph(onto,llm,'fake-model').invoke({'question':'삼성전자 현재가'})
    result=list(state['results'].values())
    events = read(trace)
    assert result[0]['params']['FID_INPUT_ISCD'] == '005930'
    assert len({e['run_id'] for e in events}) == 1
    assert [e['sequence'] for e in events] == list(range(1,len(events)+1))
    by_stage = {e['stage']: e for e in events if e['event']=='end'}
    assert 'ontology/loader.py · load' in by_stage
    assert 'relations.py · search_relations' in by_stage
    assert 'relations.py · question_relations' in by_stage
    assert by_stage['planner.py · split_question']['output']['tasks'][0]['entity']=='삼성전자'
    assert by_stage['kis_planner.py · plan_kis_task']['output']['params']['FID_INPUT_ISCD']=='005930'
    call = next(e for e in events if e['stage'].startswith('llm_client.py · call_llm') and e['event']=='start')
    assert 'llm' not in call['input']
    assert call['input']['request']['messages'][0]['content']=='삼성전자 현재가'
    assert call['parent_span_id'] is not None


def test_error_and_secrets(tmp_path, monkeypatch):
    secret = 'sk-ant-test-private-value'
    monkeypatch.setenv('ANTHROPIC_API_KEY', secret)
    @traced('failure')
    def fail(payload):
        raise ValueError(f'실패 {secret}')
    with ExecutionTrace(tmp_path, console=False) as trace:
        with pytest.raises(ValueError):
            fail({'api_key': secret, 'question': secret})
    text = trace.path.read_text()
    assert secret not in text
    events = read(trace)
    assert events[-1]['event']=='error'
    assert events[-1]['error']['type']=='ValueError'
    assert 'duration_ms' in events[-1]


def test_held_plan_is_visible(tmp_path):
    from planner import Plan
    onto = load(Path(__file__).resolve().parents[1])
    with ExecutionTrace(tmp_path, console=False) as trace:
        graph=build_graph(onto,None,'fake',plan_fn=lambda *a,**kw:Plan(clarifications=['기간을 알려주세요']))
        state=graph.invoke({'question':'재무'})
        assert state['results']=={}
    events=read(trace)
    assert state['answer']=='기간을 알려주세요'
    assert not any(e['stage']=='workflow.py · kis_agent' for e in events)
