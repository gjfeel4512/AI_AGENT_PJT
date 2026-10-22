"""최종 모델에는 검증한 값과 고객 답변에 필요한 정보만 전달한다."""
import json
from types import SimpleNamespace

from ontology import load
from api_models import ApiPlan as Plan
from workflow import ROOT
from answer_writer import answer_payload, write_answer
from result_collector import api_result_payload


def test_writer_receives_values_table_and_failures_without_internal_dump():
    plan=Plan.model_validate({'tasks':[
        {'id':'p','question':'삼성전자 호가','agent':'market','entity':'삼성전자','target':'stock',
         'provides':'orderbook','period':{'kind':'realtime','text':'현재'}},
        {'id':'f','question':'SK하이닉스 현재가','agent':'market','entity':'SK하이닉스','target':'stock',
         'provides':'price','period':{'kind':'realtime','text':'현재'}}]})
    table='| 단계 | 매도호가 |\n| --- | --- |\n| 1 | 221,000 |'
    state={'question':'삼성전자 호가와 SK하이닉스 현재가','plan':plan,'results':{
        'p':{'status':'queried','answer':'노출하면 안 되는 개발용 답변',
             'calls':[{'api_id':'internal-api','params':{'APP_SECRET':'private-value'}}],
             'response_check':{'values':{'price':{'value':'221000','unit':'원','api_id':'internal-api'}},
                               'date_verified':False},
             'tables':{'orderbook':table},
             'executed_calls':[{'retrieved_at':'2026-10-21T14:05:12+09:00','api_id':'internal-api'}],
             'price_context':{'is_open':True,'venue':'KRX','reference_business_date':'20261021',
                              'notice':'정규장 장 중','verification':'검증 내부 문구'}},
        'f':{'status':'failed','error':'조회에 실패했습니다.'}}}
    onto=load(ROOT)
    state['collected']={'results':[api_result_payload(task,state['results'][task.id],onto) for task in plan.tasks]}
    payload=answer_payload(state,onto)
    text=json.dumps(payload,ensure_ascii=False)
    for internal in ('APP_SECRET','private-value','internal-api','검증 내부 문구','개발용 답변'):
        assert internal not in text
    assert payload['results'][0]['tables']['orderbook']==table
    assert payload['results'][1]['issue']=='조회에 실패했습니다.'
    def create(**kwargs):
        assert 'tools' not in kwargs
        assert json.loads(kwargs['messages'][0]['content'])==payload
        return SimpleNamespace(content=[SimpleNamespace(type='text',text='고객용 답변\n'+table)])
    assert write_answer(state,onto,SimpleNamespace(messages=SimpleNamespace(create=create)),'fake')=='고객용 답변\n'+table
