"""종합 분류는 작은 담당 목차만 받고 API 지원 도구로 후보 존재를 확인한다."""
from types import SimpleNamespace
from pathlib import Path
import json
import pytest
from ontology import load
from planner import route_question
from routing_models import RoutePlan,ServiceTask,validate_route
from capability_catalog import check_capability,service_index

ROOT=Path(__file__).resolve().parents[1]


def block(name,data,id='t'):
    return SimpleNamespace(type='tool_use',id=id,name=name,input=data)


def test_router_has_no_full_api_or_reference_payload():
    calls=[]
    def create(**kwargs):
        calls.append(True)
        initial=json.loads(kwargs['messages'][0]['content'])
        assert set(initial)=={'question','today','services'}
        assert 'FID_INPUT_ISCD' not in kwargs['system']+kwargs['messages'][0]['content']
        assert 'stock_code' not in kwargs['messages'][0]['content']
        if len(calls)==1:return SimpleNamespace(content=[block('check_capability',{'topic':'price'})])
        return SimpleNamespace(content=[block('submit_route',{'tasks':[
            {'id':'a','question':'삼성전자 현재가','service':'api'},
            {'id':'f','question':'삼성전자 부채비율','service':'financial'},
            {'id':'r','question':'투자 보고서','service':'report','depends_on':['a','f']}]})])
    plan=route_question('현재가와 부채비율로 보고서',load(ROOT),SimpleNamespace(messages=SimpleNamespace(create=create)),'fake')
    assert [task.service for task in plan.tasks]==['api','financial','report']
    assert plan.tasks[-1].depends_on==['a','f']


def test_invalid_router_field_gets_model_feedback():
    count=[]
    def create(**kwargs):
        count.append(True)
        if len(count)==1:return SimpleNamespace(content=[block('submit_route',{'tasks':[],'history':{}},'bad')])
        result=kwargs['messages'][-1]['content'][0]
        assert result['is_error'] and result['tool_use_id']=='bad'
        return SimpleNamespace(content=[block('submit_route',{'tasks':[{'id':'f','question':'재무제표','service':'financial'}]})])
    assert route_question('재무제표',load(ROOT),SimpleNamespace(messages=SimpleNamespace(create=create)),'fake').tasks[0].service=='financial'


def test_capability_catalog_is_derived_and_not_an_execution_promise():
    onto=load(ROOT)
    assert check_capability(onto,product='stock',topic='price',data_kind='spot')['status']=='candidate_found'
    assert check_capability(onto,product='stock',topic='nav')['status']=='no_registered_candidate'
    assert not next(item for item in service_index(onto) if item['service']=='report')['connected']


def test_route_dependencies_checked():
    with pytest.raises(ValueError,match='순환'):
        validate_route(RoutePlan(tasks=[ServiceTask(id='a',question='a',service='api',depends_on=['b']),
                                       ServiceTask(id='b',question='b',service='report',depends_on=['a'])]))
