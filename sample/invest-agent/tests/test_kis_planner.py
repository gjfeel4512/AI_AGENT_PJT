"""KIS reference가 실제 프롬프트에 들어가고 모델 선택이 검증되는지 확인한다."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ontology import load
from planner import Task
from kis_planner import plan_kis_task
from workflow import ROOT
from harness_fake import with_reads


def task():
    return Task.model_validate(dict(id='k',question='삼성전자 최근 한 달 외국인 순매수',agent='market',
        entity='삼성전자',target='stock',provides='investor_flow',investor_type='foreign',measure='net_buy',
        period=dict(kind='range',text='최근 한 달',start='2026-09-20',end='2026-10-20')))


def payload():
    return dict(calls=[dict(api_id='kis.investor_by_stock_daily',params={
        'FID_COND_MRKT_DIV_CODE':'J','FID_INPUT_ISCD':'005930','FID_INPUT_DATE_1':'20261020',
        'FID_ORG_ADJ_PRC':'','FID_ETC_CLS_CODE':''})],reason='종목별 기간 수급 조회',postprocessing=[
        dict(operation='filter',field='date',operator='between',value=['2026-09-20','2026-10-20']),
        dict(operation='filter',field='investor_type',operator='eq',value='foreign')])


def run(data, capture=None):
    def create(**kw):
        if capture is not None: capture.update(kw)
        return SimpleNamespace(content=[SimpleNamespace(type='tool_use',name='submit_kis_plan',input=data)])
    return plan_kis_task(task(),load(ROOT),SimpleNamespace(messages=SimpleNamespace(create=with_reads(create))),
                         'fake','실제 reference 지침: 요청 기간과 투자자를 필터하라')


def test_reference_drives_llm_and_steps_preserved():
    captured={}
    result=run(payload(),captured)
    assert '실제 reference 지침' in captured['system']
    assert 'kis.investor_by_stock_daily' in str(captured['messages'])
    assert result['consulted']['skills'] == ['kis-investor-flow']
    assert result['postprocessing'][0]['value']==['2026-09-20','2026-10-20']
    assert result['status']=='prepared_only'
    assert 'reference' not in result


@pytest.mark.parametrize('mutation', ['wrong_stock','wrong_date','unknown_param','wrong_api','missing_filter','unknown_field'])
def test_invalid_llm_choice_is_rejected(mutation):
    data=payload()
    if mutation=='wrong_stock': data['calls'][0]['params']['FID_INPUT_ISCD']='000660'
    if mutation=='wrong_date': data['calls'][0]['params']['FID_INPUT_DATE_1']='20250101'
    if mutation=='unknown_param': data['calls'][0]['params']['INVENTED']='1'
    if mutation=='wrong_api': data['calls'][0]['api_id']='kis.inquire_price'
    if mutation=='missing_filter': data['postprocessing']=[]
    if mutation=='unknown_field': data['postprocessing'].append(dict(operation='sort',field='invented',direction='descending'))
    with pytest.raises(ValueError): run(data)


def test_unsupported_is_distinct_from_clarification():
    result=run(dict(reason='범위 부족',unsupported='전체 시장 수집기가 없습니다'))
    assert result['status']=='unsupported' and '수집기' in result['answer']
    result=run(dict(reason='조건 부족',clarifications=['조회 기간은?']))
    assert result['status']=='needs_input'


def test_direct_submission_without_reading_is_rejected():
    llm = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw:
        SimpleNamespace(content=[SimpleNamespace(type='tool_use', name='submit_kis_plan', input=payload())])))
    with pytest.raises(ValueError, match='reference'):
        plan_kis_task(task(), load(ROOT), llm, 'fake', 'KIS 역할')


def test_initial_prompt_has_index_without_full_api_inputs():
    requests = []
    def final(**kw):
        return SimpleNamespace(content=[SimpleNamespace(type='tool_use', name='submit_kis_plan', input=payload())])
    scripted = with_reads(final)
    def create(**kw):
        requests.append(kw['messages'][0]['content'])
        if len(requests) == 1:
            assert 'kis-investor-flow' in kw['system']
            assert 'FID_INPUT_ISCD' not in kw['system'] + kw['messages'][0]['content']
        return scripted(**kw)
    result = plan_kis_task(task(), load(ROOT), SimpleNamespace(messages=SimpleNamespace(create=create)), 'fake', 'KIS 역할')
    assert result['consulted']['references'] == ['kis-investor-flow/references/flow.md']
    assert len(requests) == 5


def test_unregistered_reference_is_rejected():
    from harness import read_reference
    with pytest.raises(ValueError):
        read_reference('kis-price', '../../../../.env')


def test_relationship_search_cannot_drop_task_conditions():
    def create(**kw):
        return SimpleNamespace(content=[SimpleNamespace(type='tool_use', id='x', name='search_relations',
            input={'intent': {'target': ['stock'], 'provides': ['price']}})])
    with pytest.raises(ValueError, match='Task 조건'):
        plan_kis_task(task(), load(ROOT), SimpleNamespace(messages=SimpleNamespace(create=create)), 'fake', 'KIS 역할')
