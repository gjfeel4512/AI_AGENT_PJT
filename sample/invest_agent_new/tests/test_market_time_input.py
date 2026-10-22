"""대화형 시간 입력의 해석과 그래프→조회→답변까지 테스트 시각 전달."""
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo
import json

import pytest

from market_clock import parse_market_time
from ontology import load
from api_models import ApiPlan as Plan
from workflow import ROOT
from graph_helpers import build_api_graph,api_result
from quote_executor import execute_quote

NOW=datetime(2026,10,21,14,0,tzinfo=ZoneInfo('Asia/Seoul'))


@pytest.mark.parametrize('value',['pass','PASS',' pass '])
def test_pass_uses_real_clock(value):
    assert parse_market_time(value,now=NOW) is None


@pytest.mark.parametrize('value',['24:00','08:60','8:30','','abc'])
def test_invalid_time_rejected(value):
    with pytest.raises(ValueError,match='HH:MM'):
        parse_market_time(value,now=NOW)


@pytest.mark.parametrize('value,session,venue',[
    ('05:00','previous_close','KRX'),('08:00','nxt_premarket','NXT'),
    ('08:50','opening_auction','KRX'),('09:00','regular','KRX'),
    ('15:20','closing_auction','KRX'),('15:30','nxt_after_auction','NXT'),
    ('15:40','nxt_aftermarket','NXT'),('20:00','closed','KRX'),('00:30','closed','KRX')])
def test_input_reaches_context_and_final_llm(value,session,venue):
    test_time=parse_market_time(value,now=NOW)
    assert test_time.date()==NOW.date()
    onto=load(ROOT)
    plan=Plan.model_validate({'tasks':[{'id':'p','question':'삼성전자 현재가','entity':'삼성전자',
        'agent':'market','target':'stock','provides':'price','period':{'text':'현재','kind':'realtime'}}]})
    sent=[]
    def get(url,**kwargs):
        sent.append(kwargs['params'])
        return SimpleNamespace(raise_for_status=lambda:None,
                               json=lambda:{'rt_cd':'0','output':{'stck_prpr':'221000','prdy_vrss':'1000','prdy_ctrt':'1.25'}})
    def runner(task,prepared):
        return execute_quote(task,onto,prepared,auth=SimpleNamespace(headers=lambda tr:{}),
                             session=SimpleNamespace(get=get))
    def create(**kwargs):
        data=json.loads(kwargs['messages'][0]['content'])['results'][0]
        assert data['test_market_time']==test_time.isoformat()
        assert data['market']['session']==session and data['market']['venue']==venue
        assert data['session_description']
        assert data['values']['price']['value']=='221000'
        return SimpleNamespace(content=[SimpleNamespace(type='text',text='테스트 시각 기준 안내')])
    graph=build_api_graph(onto,plan.tasks,llm=SimpleNamespace(messages=SimpleNamespace(create=create)),quote_executor=runner,market_time=test_time)
    state=graph.invoke({'question':'삼성전자 현재가'})
    result=api_result(state)
    assert result['price_context']['checked_at']==test_time.isoformat()
    assert result['test_market_time']==test_time.isoformat()
    assert sent[0]['FID_COND_MRKT_DIV_CODE']==('NX' if venue=='NXT' else 'J')
    assert state['answer']=='테스트 시각 기준 안내'
