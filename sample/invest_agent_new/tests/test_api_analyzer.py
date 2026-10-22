"""Reference의 실제 선택 로딩과 의미 분석만 수행하는 API 모델을 검사한다."""
from pathlib import Path
from types import SimpleNamespace
import json
import pytest
from ontology import load
from api_analyzer import analyze_api,materialize_request,ApiIntent
from api_models import ApiPlan
from api_validation import validate_plan

ROOT=Path(__file__).resolve().parents[1]


def block(name,data,id='t'):
    return SimpleNamespace(type='tool_use',id=id,name=name,input=data)


def test_api_model_reads_only_selected_reference_and_corrects_schema():
    calls=[]
    request={'question':'삼성전자 현재가','entity':'삼성전자','topic':'price'}
    def create(**kwargs):
        calls.append(True)
        initial=json.loads(kwargs['messages'][0]['content'])
        assert 'reference_index' in initial and 'history_catalog' not in initial
        assert '장 개시' not in kwargs['system']
        if len(calls)==1:
            assert 'FID_INPUT_ISCD' not in kwargs['messages'][0]['content']
            return SimpleNamespace(content=[block('read_reference',{'skill':'kis-single-quote','path':'references/current-price.md'},'ref')])
        if len(calls)==2:
            return SimpleNamespace(content=[block('submit_api_analysis',{'requests':[request|{'action':'inquire'}]},'bad')])
        feedback=kwargs['messages'][-1]['content'][0]
        assert feedback['is_error'] and feedback['tool_use_id']=='bad'
        return SimpleNamespace(content=[block('submit_api_analysis',{'requests':[request]})])
    analysis=analyze_api('삼성전자 현재가',load(ROOT),SimpleNamespace(messages=SimpleNamespace(create=create)),'fake')
    assert analysis.requests[0].entity=='삼성전자' and len(calls)==3


def test_product_and_fixed_classification_are_filled_by_python():
    onto=load(ROOT)
    task=materialize_request(ApiIntent(question='KODEX 200 현재가',entity='KODEX 200'),onto,'a:1')
    assert task.quote.product=='etf' and task.quote.business=='quote' and task.period.kind=='realtime'
    validate_plan(ApiPlan(tasks=[task]),onto)


def test_history_no_period_is_valid_and_defaults_stay_in_python():
    task=materialize_request(ApiIntent(question='일별 외국인 수급',entity='삼성전자',topic='investor_flow',
        data_kind='history',series='day',investor_types=['foreign']),load(ROOT),'a:1')
    assert task.history.end_date is None and task.history.investor_types==['foreign']


def test_invalid_reference_and_wrong_product_remain_rejected():
    from harness import read_reference
    with pytest.raises(ValueError):read_reference('kis-history','../../.env')
    with pytest.raises(ValueError,match='상품'):
        materialize_request(ApiIntent(question='ETF 호가',entity='삼성전자',product='etf'),load(ROOT),'a:1')


def test_analyzer_retry_is_bounded_and_schema_is_not_relaxed():
    from llm_client import run_tool_agent
    from api_analyzer import ApiAnalysis
    calls=[]
    def create(**kwargs):
        calls.append(True)
        return SimpleNamespace(content=[block('submit_api_analysis',{'requests':[],'action':'inquire'},f'bad-{len(calls)}')])
    with pytest.raises(ValueError,match='최대 응답 횟수'):
        run_tool_agent(SimpleNamespace(messages=SimpleNamespace(create=create)),'fake',system='test',payload={},
                       output_model=ApiAnalysis,submit_name='submit_api_analysis',max_rounds=2)
    assert len(calls)==2


def test_history_conditions_cannot_be_silently_discarded_as_spot():
    with pytest.raises(ValueError,match='history'):
        ApiIntent(question='어제 가격',entity='삼성전자',data_kind='spot',end_date='2026-10-20')
    with pytest.raises(ValueError,match='history'):
        ApiIntent(question='일별 가격',entity='삼성전자',data_kind='spot',series='day')
