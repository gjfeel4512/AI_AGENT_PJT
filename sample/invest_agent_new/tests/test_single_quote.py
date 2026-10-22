"""요청 1~9를 검증: 업무 분류·필수 입력·복수 출력·API 보완·영업일·8개 시간대."""
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from ontology import load
from api_models import ApiTask as Task, ApiPlan as Plan
from quote_models import QuoteRequest
from quote_tools import prepare_quote, check_quote_outputs
from market_clock import quote_context
from kis_planner import plan_kis_task
from graph_helpers import build_api_graph, api_result

ROOT=Path(__file__).resolve().parents[1]
NOW=datetime(2026,10,21,10,0,tzinfo=ZoneInfo('Asia/Seoul'))


def task(kind='current',fields=None,product='stock',entity='삼성전자',**changes):
    params={'price_kind':kind,'product':product}
    if fields is not None:params['requested_fields']=fields
    params.update(changes)
    return Task(id='q',question='단일 종목 시세 요청',agent='market',entity=entity,target='stock',
        provides={'current':'price','expected':'expected_price','orderbook':'orderbook','member':'member_flow'}[kind],
        period={'kind':'realtime','text':'현재'},quote=QuoteRequest(**params))


def test_ohlc_one_api_and_exact_output_paths():
    result=prepare_quote(task(fields=['price','open','high','low']),load(ROOT),now=NOW)
    assert result['status']=='prepared_only'
    assert [c['api_id'] for c in result['calls']]==['kis.inquire_price']
    assert result['calls'][0]['params']=={'FID_COND_MRKT_DIV_CODE':'J','FID_INPUT_ISCD':'005930'}
    assert {f:s['path'] for f,s in result['output_mapping'].items()}=={
        'price':'output.stck_prpr','open':'output.stck_oprc','high':'output.stck_hgpr','low':'output.stck_lwpr','change':'output.prdy_vrss','change_rate':'output.prdy_ctrt'}
    assert result['classification']=={'business':'quote','cardinality':'single','product':'stock','price_kind':'current',
        'data_kind':'spot','series':'time','trade_session':'regular','target':'stock'}


def test_missing_output_is_covered_by_second_api():
    result=prepare_quote(task(fields=['price','expected_price']),load(ROOT),now=NOW)
    assert [c['api_id'] for c in result['calls']]==['kis.inquire_price','kis.inquire_asking_price_exp_ccn']
    assert result['output_mapping']['expected_price']['path']=='output2.antc_cnpr'


@pytest.mark.parametrize('kind,api,field',[('expected','kis.inquire_asking_price_exp_ccn','expected_price'),
    ('member','kis.inquire_member','member_flow'),('orderbook','kis.inquire_asking_price_exp_ccn','orderbook')])
def test_special_request_uses_specific_api(kind,api,field):
    result=prepare_quote(task(kind),load(ROOT),now=NOW)
    assert [c['api_id'] for c in result['calls']]==[api]
    assert field in result['output_mapping']


def test_etf_orderbook_has_distinct_endpoint_and_product_check():
    result=prepare_quote(task('orderbook',product='etf',entity='KODEX 200'),load(ROOT),now=NOW)
    assert result['calls'][0]['path']=='/uapi/etfetn/v1/quotations/inquire-asking-price'
    assert result['calls'][0]['tr_id']=='FHPST02400200'
    assert result['params']['FID_INPUT_ISCD']=='069500'
    assert prepare_quote(task('orderbook',product='etf'),load(ROOT),now=NOW)['status']=='needs_input'
    assert prepare_quote(task('orderbook',product='etf',entity='KODEX 200',venue='NXT'),load(ROOT),now=NOW)['status']=='needs_input'


@pytest.mark.parametrize('entity',['','알수없는종목'])
def test_symbol_required_returns_customer_question(entity):
    result=prepare_quote(task(entity=entity),load(ROOT),now=NOW)
    assert result['status']=='needs_input' and result['clarifications'] and result['calls']==[]


def test_required_missing_value_is_distinct_from_missing_definition():
    onto=load(ROOT)
    onto.capabilities['kis.inquire_price']['inputs']['CUSTOMER_OPTION']={'required':True,'from':'customer.option'}
    result=prepare_quote(task(),onto,now=NOW)
    assert result['status']=='needs_input' and result['missing_inputs'][0]['input']=='CUSTOMER_OPTION'
    del onto.capabilities['kis.inquire_price']['inputs']['CUSTOMER_OPTION']['required']
    assert prepare_quote(task(),onto,now=NOW)['status']=='configuration_error'


def test_unsupported_field_does_not_return_partial_success():
    result=prepare_quote(task(fields=['price','invented_metric']),load(ROOT),now=NOW)
    assert result['status']=='unsupported' and result['missing_outputs']==['invented_metric'] and not result['calls']


@pytest.mark.parametrize('clock,session,date',[('04:59','closed','20261020'),('05:00','previous_close','20261020'),
    ('07:59','previous_close','20261020'),('08:00','nxt_premarket','20261021'),('08:49','nxt_premarket','20261021'),
    ('08:50','opening_auction','20261021'),('08:59','opening_auction','20261021'),('09:00','regular','20261021'),
    ('15:19','regular','20261021'),('15:20','closing_auction','20261021'),('15:29','closing_auction','20261021'),
    ('15:30','nxt_after_auction','20261021'),('15:39','nxt_after_auction','20261021'),
    ('15:40','nxt_aftermarket','20261021'),('19:59','nxt_aftermarket','20261021'),('20:00','closed','20261021')])
def test_time_boundaries(clock,session,date):
    onto=load(ROOT)
    ctx=quote_context(onto.calendar,onto.quote_policy,now=datetime.fromisoformat(f'2026-10-21T{clock}:00+09:00'))
    assert ctx['session']==session and ctx['reference_business_date']==date
    assert ctx['observed_at'] is None and ctx['date_source']=='calendar_inferred'


def test_holiday_and_bank_business_day_differ():
    onto=load(ROOT)
    onto.calendar['20261021']['opnd_yn']='N'
    onto.calendar['20261021']['bzdy_yn']='Y'
    result=prepare_quote(task(),onto,now=NOW)
    assert result['price_context']['reference_business_date']=='20261020'
    assert result['price_context']['is_open'] is False
    assert result['price_context']['is_business_day']=='Y'
    assert '20261020' in result['notice']


def test_weekend_and_missing_prior_year_never_guess():
    onto=load(ROOT)
    sunday=datetime.fromisoformat('2026-10-25T10:00:00+09:00')
    result=quote_context(onto.calendar,onto.quote_policy,now=sunday)
    assert result['reference_business_date']=='20261023'
    del onto.calendar['20261024']
    assert quote_context(onto.calendar,onto.quote_policy,now=sunday)['status']=='missing_calendar'
    onto=load(ROOT)
    assert quote_context(onto.calendar,onto.quote_policy,now=datetime.fromisoformat('2026-01-01T06:00:00+09:00'))['status']=='missing_calendar'


def test_krx_query_is_not_labelled_as_nxt_price():
    result=prepare_quote(task(venue="KRX"),load(ROOT),now=datetime.fromisoformat('2026-10-21T16:00:00+09:00'))
    assert result['params']['FID_COND_MRKT_DIV_CODE']=='J'
    assert '조회는 KRX 기준' in result['notice']
    nxt=prepare_quote(task(venue='NXT'),load(ROOT),now=NOW)
    assert nxt['params']['FID_COND_MRKT_DIV_CODE']=='NX'


def test_response_empty_field_schedules_supplement_and_merge():
    onto=load(ROOT);t=task(fields=['price','high']);prepared=prepare_quote(t,onto,now=NOW)
    body={'rt_cd':'0','output':{'stck_prpr':'73,200','prdy_vrss':'1000','prdy_ctrt':'1.25','stck_hgpr':''}}
    result=check_quote_outputs(t,onto,prepared,{'kis.inquire_price':body})
    assert result['status']=='needs_additional_calls' and result['missing_outputs']==['high']
    assert result['supplemental_calls'][0]['api_id']=='kis.inquire_asking_price_exp_ccn'
    complete=check_quote_outputs(t,onto,prepared,{'kis.inquire_price':body,
        'kis.inquire_asking_price_exp_ccn':{'rt_cd':'0','output2':{'stck_hgpr':'74000'}}})
    assert complete['status']=='outputs_available' and complete['values']['high']['value']=='74000'
    assert complete['values']['price']['value']=='73200' and complete['date_verified'] is False


def test_zero_price_not_invented_as_valid_trade_and_zero_volume_valid():
    onto=load(ROOT);t=task(fields=['price','volume']);p=prepare_quote(t,onto,now=NOW)
    r=check_quote_outputs(t,onto,p,{'kis.inquire_price':{'rt_cd':'0','output':{'stck_prpr':'0','acml_vol':'0'}}})
    assert 'price' in r['missing_outputs'] and r['values']['volume']['value']=='0'


def test_seoul_timezone_conversion():
    onto=load(ROOT)
    ctx=quote_context(onto.calendar,onto.quote_policy,now=datetime.fromisoformat('2026-10-21T00:00:00+00:00'))
    assert ctx['session']=='regular' and '+09:00' in ctx['checked_at']
    with pytest.raises(ValueError):quote_context(onto.calendar,onto.quote_policy,now=datetime(2026,10,21))




def test_full_graph_preserves_ohlc_fields_and_multi_api_selection():
    onto=load(ROOT);t=task(fields=['price','open','high','low','expected_price'])
    graph=build_api_graph(onto,[t])
    state=graph.invoke({'question':'삼성전자 현재가 시가 고가 저가 예상체결가'})
    result=api_result(state)
    assert result['status']=='prepared_only'
    assert set(result['output_mapping'])=={'price','open','high','low','expected_price','change','change_rate'}
    assert len(result['calls'])==2 and result['selection_source']=='ontology_python'


def test_http_executor_calls_supplement_when_primary_field_missing():
    from quote_executor import execute_quote
    onto=load(ROOT);t=task(fields=['price','high']);p=prepare_quote(t,onto,now=NOW)
    requests=[]
    def get(url,**kw):
        requests.append((url,kw))
        body=({'rt_cd':'0','output':{'stck_prpr':'73200','prdy_vrss':'1000','prdy_ctrt':'1.25','stck_hgpr':''}} if len(requests)==1 else
              {'rt_cd':'0','output2':{'stck_hgpr':'74000'}})
        return SimpleNamespace(raise_for_status=lambda:None,json=lambda:body)
    result=execute_quote(t,onto,p,auth=SimpleNamespace(headers=lambda tr:{'tr_id':tr}),
                         session=SimpleNamespace(get=get))
    assert result['status']=='queried' and len(requests)==2
    assert requests[0][1]['params']['FID_INPUT_ISCD']=='005930'
    assert requests[1][0].endswith('/inquire-asking-price-exp-ccn')
    assert result['response_check']['values']['high']['value']=='74000'
    assert '실제 가격 기준일은 응답으로 확정되지 않음' not in result['answer']


def test_http_executor_never_fakes_missing_fields_as_success():
    from quote_executor import execute_quote
    onto=load(ROOT);t=task();p=prepare_quote(t,onto,now=NOW)
    def get(*a,**kw):
        return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'rt_cd':'1'})
    result=execute_quote(t,onto,p,auth=SimpleNamespace(headers=lambda *a:{}),session=SimpleNamespace(get=get))
    assert result['status']=='missing_outputs' and result['response_check']['values']=={}
    assert len(result['executed_calls'])<=3


def test_http_executor_rejects_changed_symbol_before_network():
    from quote_executor import execute_quote
    onto=load(ROOT);t=task();p=prepare_quote(t,onto,now=NOW)
    p['calls'][0]['params']['FID_INPUT_ISCD']='000660'
    with pytest.raises(ValueError,match='실행 입력'):
        execute_quote(t,onto,p,auth=None,session=None)


@pytest.mark.parametrize('product,api_id,group,tr_id', [
    ('stock','kis.inquire_asking_price_exp_ccn','output1','FHKST01010200'),
    ('etf','kis.etf_inquire_asking_price','output','FHPST02400200'),
])
def test_orderbook_http_response_becomes_ten_level_table(product,api_id,group,tr_id,tmp_path):
    from quote_executor import execute_quote
    from execution_trace import ExecutionTrace
    import json
    onto=load(ROOT)
    t=task('orderbook',product=product,entity='KODEX 200' if product=='etf' else '삼성전자')
    prepared=prepare_quote(t,onto,now=NOW)
    book={f'{prefix}{n}':str(base+n) for prefix,base in
          [('askp',73000),('bidp',72000),('askp_rsqn',1000),('bidp_rsqn',2000)] for n in range(1,11)}
    sent=[]
    def get(url,**kwargs):
        sent.append((url,kwargs))
        return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'rt_cd':'0',group:book})
    with ExecutionTrace(tmp_path,console=False) as trace:
        result=execute_quote(t,onto,prepared,
                             auth=SimpleNamespace(headers=lambda tr:{'tr_id':tr,'authorization':'private-test-token','appkey':'private-test-key'}),
                             session=SimpleNamespace(get=get))
    trace_text=trace.path.read_text()
    assert 'private-test-token' not in trace_text and 'private-test-key' not in trace_text
    events=[json.loads(line) for line in trace_text.splitlines()]
    ended={event['stage']:event for event in events if event['event']=='end'}
    assert ended['quote_executor.py · request_quote / KIS GET']['output'][group]['askp1']=='73001'
    assert 'auth' not in ended['quote_executor.py · request_quote / KIS GET'].get('input',{})
    assert '| 10 |' in ended['quote_executor.py · render_orderbook']['output']
    for stage in ['quote_tools.py · quote_intent','quote_tools.py · required_inputs','quote_tools.py · _extract']:
        assert stage in ended
    assert result['status']=='queried'
    assert sent[0][1]['headers']['tr_id']==tr_id
    assert sent[0][1]['params']=={'FID_COND_MRKT_DIV_CODE':'J',
                                'FID_INPUT_ISCD':'069500' if product=='etf' else '005930'}
    assert result['executed_calls'][0]['api_id']==api_id
    assert '| 1 | 73,001 | 72,001 | 1,001 | 2,001 |' in result['answer']
    assert '| 10 | 73,010 | 72,010 | 1,010 | 2,010 |' in result['answer']


def test_expected_price_executes_and_reads_output2():
    from quote_executor import execute_quote
    onto=load(ROOT);t=task('expected',venue='INTEGRATED');p=prepare_quote(t,onto,now=NOW)
    def get(url,**kwargs):
        assert url.endswith('/inquire-asking-price-exp-ccn')
        assert kwargs['params']['FID_COND_MRKT_DIV_CODE']=='UN'
        return SimpleNamespace(raise_for_status=lambda:None,
                               json=lambda:{'rt_cd':'0','output2':{'antc_cnpr':'73200'}})
    result=execute_quote(t,onto,p,auth=SimpleNamespace(headers=lambda tr:{}),session=SimpleNamespace(get=get))
    assert result['status']=='queried' and '예상체결가: 73200 원' in result['answer']


def test_member_supports_attached_integrated_market_parameter():
    result=prepare_quote(task('member',venue='INTEGRATED'),load(ROOT),now=NOW)
    assert result['status']=='prepared_only'
    assert result['params']['FID_COND_MRKT_DIV_CODE']=='UN'




def test_output_relation_provenance_is_quote_yaml():
    from relations import question_relations
    result=question_relations(load(ROOT),'삼성전자 시가와 예상체결가')
    paths=[p for p in result['term_paths'] if p['term']=='시가']
    assert any(p['edges'][1]['relation']=='produces' and p['edges'][1]['source']=='knowledge/quote_apis.yaml' for p in paths)



@pytest.mark.parametrize('clock,code',[('08:30','NX'),('08:55','J'),('10:00','J'),('15:35','NX'),('16:00','NX'),('20:00','J')])
def test_auto_venue_follows_requested_time_policy(clock,code):
    result=prepare_quote(task(),load(ROOT),now=datetime.fromisoformat(f'2026-10-21T{clock}:00+09:00'))
    assert result['params']['FID_COND_MRKT_DIV_CODE']==code


def test_etf_auto_stays_in_supported_krx_venue_after_hours():
    result=prepare_quote(task('orderbook',product='etf',entity='KODEX 200'),load(ROOT),
        now=datetime.fromisoformat('2026-10-21T16:00:00+09:00'))
    assert result['params']['FID_COND_MRKT_DIV_CODE']=='J'
    assert '조회는 KRX 기준' in result['notice']


@pytest.mark.parametrize('product,entity,api_id',[
    ('stock','삼성전자','kis.inquire_price'),('etf','KODEX 200','kis.etf_inquire_price')])
@pytest.mark.parametrize('sign,amount,rate',[('2','1000','1.25'),('5','-1000','-1.25'),('3','0','0')])
def test_price_always_includes_signed_daily_change(product,entity,api_id,sign,amount,rate):
    from result_collector import api_result_payload
    onto=load(ROOT);t=task(product=product,entity=entity)
    prepared=prepare_quote(t,onto,now=NOW)
    assert set(prepared['output_mapping'])=={'price','change','change_rate'}
    assert [call['api_id'] for call in prepared['calls']]==[api_id]
    body={'rt_cd':'0','output':{'stck_prpr':'73200','prdy_vrss':'0' if sign=='3' else '1000',
                              'prdy_ctrt':'0' if sign=='3' else '1.25','prdy_vrss_sign':sign}}
    checked=check_quote_outputs(t,onto,prepared,{api_id:body})
    assert checked['missing_outputs']==[]
    assert checked['values']['change']['value']==amount
    assert checked['values']['change_rate']['value']==rate
    result=prepared | {'status':'queried','response_check':checked}
    payload={'results':[api_result_payload(t,result,onto)]}
    assert payload['results'][0]['values']['change_rate']['value']==rate
    assert set(payload['results'][0]['requested_fields'])=={'price','change','change_rate'}
