"""Python의 API·입력 결정과 준비 계획 검증."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ontology import load
from api_models import ApiTask as Task
from kis_planner import plan_kis_task
from workflow import ROOT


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


def test_python_assembles_api_params_and_filters():
    result=plan_kis_task(task(),load(ROOT))
    assert result['status']=='prepared_only'
    assert result['calls']==payload()['calls']
    assert result['postprocessing'][0]['value']==['2026-09-20','2026-10-20']
    assert result['selection_source']=='ontology_python'


@pytest.mark.parametrize('mutation', ['wrong_stock','wrong_date','unknown_param','wrong_api','missing_filter','unknown_field'])
def test_invalid_prepared_plan_is_rejected(mutation):
    from kis_planner import KisPlan, validate_kis_plan
    data=payload()
    if mutation=='wrong_stock': data['calls'][0]['params']['FID_INPUT_ISCD']='000660'
    if mutation=='wrong_date': data['calls'][0]['params']['FID_INPUT_DATE_1']='20250101'
    if mutation=='unknown_param': data['calls'][0]['params']['INVENTED']='1'
    if mutation=='wrong_api': data['calls'][0]['api_id']='kis.inquire_price'
    if mutation=='missing_filter': data['postprocessing']=[]
    if mutation=='unknown_field': data['postprocessing'].append(dict(operation='sort',field='invented',direction='descending'))
    with pytest.raises(ValueError):
        validate_kis_plan(KisPlan.model_validate(data),task(),load(ROOT))


def test_unregistered_reference_is_rejected():
    from harness import read_reference
    with pytest.raises(ValueError):
        read_reference('kis-price', '../../../../.env')
