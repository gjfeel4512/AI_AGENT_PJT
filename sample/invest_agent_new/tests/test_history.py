"""첨부 history 규칙: 시간/날짜 연결, 실제 HTTP 입력, 반환 구간·열·페이지 검사."""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo
import json

import pytest
from ontology import load
from api_models import ApiTask as Task, ApiPlan as Plan
from api_validation import validate_plan
from api_analyzer import analyze_api
from history_models import HistoryRequest
from history_tools import prepare_history,history_window
from history_executor import execute_history,filter_history_rows
from answer_writer import answer_payload
from graph_helpers import build_api_graph,api_result

ROOT=Path(__file__).resolve().parents[1]
NOW=datetime(2026,10,21,14,0,tzinfo=ZoneInfo('Asia/Seoul'))


def task(kind='price',series='day',product='stock',**kwargs):
    return Task(id='h',question='history 조회',entity='KODEX 200' if product=='etf' else '삼성전자',
        agent='market',target='stock',provides={'price':'price','investor':'investor_flow','program':'program_flow',
        'foreign_broker':'foreign_broker_flow','nav':'nav','credit':'credit_balance','member':'member_flow'}[kind],
        period={'kind':'unspecified','text':'history'},
        history=HistoryRequest(data_type=kind,series=series,product=product,**kwargs))


def response(rows,group='output',next=''):
    return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'rt_cd':'0',group:rows},headers={'tr_cont':next})


def execute(t,bodies,onto=None,**kwargs):
    onto=onto or load(ROOT);prepared=prepare_history(t,onto,now=NOW);calls=[]
    def get(url,**kw):calls.append((url,kw));return bodies.pop(0)
    auth=SimpleNamespace(headers=lambda tr,cont='':{'tr_id':tr,'tr_cont':cont})
    result=execute_history(t,onto,prepared,auth=auth,session=SimpleNamespace(get=get),pause=0,now=NOW,**kwargs)
    return result,calls


@pytest.mark.parametrize('kind,series,product,api,tr',[
    ('price','day','stock','inquire_daily_itemchartprice','FHKST03010100'),
    ('price','week','etf','inquire_daily_itemchartprice','FHKST03010100'),
    ('price','month','stock','inquire_daily_itemchartprice','FHKST03010100'),
    ('price','year','stock','inquire_daily_itemchartprice','FHKST03010100'),
    ('price','minute','stock','inquire_time_dailychartprice','FHKST03010230'),
    ('price','time','stock','inquire_ccnl','FHKST01010300'),
    ('investor','day','stock','investor_trade_by_stock_daily','FHPTJ04160001'),
    ('program','day','stock','program_trade_by_stock_daily','FHPPG04650201'),
    ('program','time','stock','program_trade_by_stock','FHPPG04650101'),
    ('foreign_broker','time','stock','frgnmem_pchs_trend','FHKST644400C0'),
    ('nav','minute','etf','nav_comparison_time_trend','FHPST02440100'),
    ('nav','day','etf','nav_comparison_daily_trend','FHPST02440200'),
    ('credit','day','stock','daily_credit_balance','FHPST04760000')])
def test_history_api_selection(kind,series,product,api,tr):
    onto=load(ROOT);t=task(kind,series,product);p=prepare_history(t,onto,now=NOW)
    assert p['status']=='prepared_only' and p['api']=='kis.'+api
    assert onto.capabilities[p['api']]['tr_id']==tr
    assert p['params']['FID_INPUT_ISCD']==('069500' if product=='etf' else '005930')
    assert onto.api_sources[p['api']]=='knowledge/history_apis.yaml'
    validate_plan(Plan(tasks=[t]),onto)


def test_default_dates_times_and_weekend():
    onto=load(ROOT);h=HistoryRequest(series='minute')
    w=history_window(h,onto,NOW)
    assert (w['start_date'],w['end_date'],w['start_time'],w['end_time'])==('2026-10-11','2026-10-21','13:50:00','14:00:00')
    saturday=NOW.replace(day=24)
    assert history_window(h,onto,saturday)['end_date']=='2026-10-23'


def test_explicit_dates_times_preserved_in_cross_day_minute_query():
    t=task(series='minute',start_date='2026-10-15',end_date='2026-10-21',start_time='12:00:00',end_time='13:00:00')
    p=prepare_history(t,load(ROOT),now=NOW)
    assert p['window']['start']=='2026-10-15T12:00:00'
    assert p['params']['FID_INPUT_DATE_1']=='20261021' and p['params']['FID_INPUT_HOUR_1']=='130000'
    assert 'FID_INPUT_DATE_2' not in p['params']


def test_today_minute_uses_today_api_and_hour_aggregates():
    t=task(series='hour',start_date='2026-10-21',end_date='2026-10-21',start_time='09:00:00',end_time='10:00:00',
           requested_fields=['open','high','low','price','trade_volume'])
    p=prepare_history(t,load(ROOT),now=NOW)
    assert p['api']=='kis.inquire_time_itemchartprice'
    result,calls=execute(t,[response([
        {'stck_bsop_date':'20261021','stck_cntg_hour':'090000','stck_oprc':'100','stck_hgpr':'110','stck_lwpr':'90','stck_prpr':'105','cntg_vol':'10'},
        {'stck_bsop_date':'20261021','stck_cntg_hour':'090100','stck_oprc':'105','stck_hgpr':'120','stck_lwpr':'95','stck_prpr':'115','cntg_vol':'20'}],group='output2')])
    row=result['history_rows'][0]
    assert row['open']=='100' and row['high']=='120' and row['low']=='90'
    assert row['price']=='115' and row['trade_volume']=='30'


def test_latest_only_program_cannot_return_requested_past_day():
    t=task('program','time',start_date='2026-10-15',end_date='2026-10-15',start_time='12:00:00',end_time='13:00:00')
    result,calls=execute(t,[response([{'bsop_hour':'123000','whol_smtn_ntby_qty':'10','whol_smtn_ntby_tr_pbmn':'20'}])])
    assert result['status']=='no_data' and result['history_rows']==[]
    assert set(calls[0][1]['params'])=={'FID_COND_MRKT_DIV_CODE','FID_INPUT_ISCD'}
    assert result['coverage']=='latest_window' and result['date_source']=='request_day_inferred'


def test_nav_minute_has_only_its_three_params_and_filters_time():
    t=task('nav','minute','etf',start_date='2026-10-21',end_date='2026-10-21',start_time='12:00:00',end_time='13:00:00')
    result,calls=execute(t,[response([{'bsop_hour':'123000','nav':'40000.5','stck_prpr':'40010','dprt':'0.02'},
                                    {'bsop_hour':'140000','nav':'40010','stck_prpr':'40020','dprt':'0.02'}])])
    assert calls[0][1]['params']=={'FID_COND_MRKT_DIV_CODE':'E','FID_INPUT_ISCD':'069500','FID_HOUR_CLS_CODE':'60'}
    assert len(result['history_rows'])==1 and result['history_rows'][0]['nav']=='40000.5'


def test_daily_price_date_filter_and_selected_columns():
    t=task(start_date='2026-10-15',end_date='2026-10-21',requested_fields=['close'])
    result,calls=execute(t,[response([{'stck_bsop_date':'20261014','stck_clpr':'100'},
                                     {'stck_bsop_date':'20261015','stck_clpr':'101'},
                                     {'stck_bsop_date':'20261021','stck_clpr':'102'}],group='output2')])
    assert result['status']=='queried' and result['history_rows']==[
        {'date':'2026-10-15','close':'101'},{'date':'2026-10-21','close':'102'}]
    assert calls[0][1]['params']['FID_INPUT_DATE_1']=='20261015'
    assert calls[0][1]['params']['FID_INPUT_DATE_2']=='20261021'


def test_date_pagination_shrinks_end_and_deduplicates():
    onto=load(ROOT);onto.capabilities['kis.inquire_daily_itemchartprice']['history']['page_limit']=2
    t=task(start_date='2026-10-15',end_date='2026-10-21',requested_fields=['close'])
    result,calls=execute(t,[response([{'stck_bsop_date':'20261021','stck_clpr':'103'},{'stck_bsop_date':'20261020','stck_clpr':'102'}],'output2'),
                            response([{'stck_bsop_date':'20261019','stck_clpr':'101'},{'stck_bsop_date':'20261015','stck_clpr':'100'}],'output2')],onto=onto)
    assert calls[1][1]['params']['FID_INPUT_DATE_2']=='20261019'
    assert len(result['history_rows'])==4 and result['status']=='queried'


def test_investor_header_continuation_and_selected_investor_unit():
    t=task('investor',investor_types=['foreign'],start_date='2026-10-15',end_date='2026-10-21')
    result,calls=execute(t,[response([{'stck_bsop_date':'20261021','frgn_ntby_qty':'-10','frgn_ntby_tr_pbmn':'-20'}],'output2','M'),
                            response([{'stck_bsop_date':'20261020','frgn_ntby_qty':'11','frgn_ntby_tr_pbmn':'22'}],'output2')])
    assert calls[0][1]['params']['FID_INPUT_DATE_1']=='20261021'
    assert calls[1][1]['headers']['tr_cont']=='N'
    assert result['columns']['foreign_net_buy_amount']['unit']=='백만원'
    assert 'institution_net_buy_volume' not in result['columns']


def test_member_history_not_spot_and_stock_nav_rejected():
    assert prepare_history(task('member'),load(ROOT),now=NOW)['status']=='unsupported'
    assert prepare_history(task('nav'),load(ROOT),now=NOW)['status']=='needs_input'


def test_credit_uses_settlement_date_not_trade_date():
    t=task('credit',start_date='2026-10-20',end_date='2026-10-21',requested_fields=['loan_balance_volume'])
    result,calls=execute(t,[response([{'stlm_date':'20261021','deal_date':'20261019','whol_loan_rmnd_stcn':'1200'}])])
    assert result['history_rows']==[{'date':'2026-10-21','loan_balance_volume':'1200'}]
    assert calls[0][1]['params']['FID_COND_SCR_DIV_CODE']=='20476'


def test_tampered_history_inputs_never_reach_network():
    onto=load(ROOT);t=task();p=prepare_history(t,onto,now=NOW)
    p['calls'][0]['params']['FID_INPUT_ISCD']='000660'
    with pytest.raises(ValueError,match='입력'):
        execute_history(t,onto,p,auth=None,session=None)


def test_repeated_page_stops_as_partial():
    t=task('investor',start_date='2026-10-15',end_date='2026-10-21',requested_fields=['foreign_net_buy_volume'])
    page=[{'stck_bsop_date':'20261021','frgn_ntby_qty':'10'}]
    result,calls=execute(t,[response(page,'output2','M'),response(page,'output2','M')])
    assert len(calls)==2 and result['status']=='partial'
    assert any('반복' in w for w in result['warnings'])


def test_history_graph_execution_and_final_payload():
    onto=load(ROOT);t=task(start_date='2026-10-15',end_date='2026-10-21',requested_fields=['close'])
    def get(*a,**kw):return response([{'stck_bsop_date':'20261021','stck_clpr':'221000'}],'output2')
    def runner(t,p):return execute_history(t,onto,p,auth=SimpleNamespace(headers=lambda *a:{}),session=SimpleNamespace(get=get),pause=0,now=NOW)
    def final(**kw):
        data=json.loads(kw['messages'][0]['content'])['results'][0]['history']
        assert data['rows'][0]['close']=='221000' and data['coverage']=='available_rows'
        return SimpleNamespace(content=[SimpleNamespace(type='text',text='일별 주가 표')])
    state=build_api_graph(onto,[t],llm=SimpleNamespace(messages=SimpleNamespace(create=final)),history_executor=runner,market_time=NOW).invoke({'question':'일별 주가'})
    assert api_result(state)['status']=='queried' and state['answer']=='일별 주가 표'


def test_default_clock_has_no_fraction_in_api_parameter():
    p=prepare_history(task(series='minute'),load(ROOT),now=NOW.replace(microsecond=123456))
    assert p['params']['FID_INPUT_HOUR_1']=='140000'


def test_explicit_single_market_is_not_silently_overridden():
    t=task('nav','minute','etf',venue='NXT')
    assert prepare_history(t,load(ROOT),now=NOW)['status']=='unsupported'


def test_midnight_defaults_and_explicit_start_date_preserved():
    onto=load(ROOT)
    early=NOW.replace(hour=0,minute=5)
    w=history_window(HistoryRequest(series='minute'),onto,early)
    assert w['start']=='2026-10-10T23:55:00'
    w=history_window(HistoryRequest(series='minute',start_date='2026-10-15'),onto,early)
    assert w['start_date']=='2026-10-15'  # 명시한 날짜는 바꾸지 않는다


def test_daily_bar_ignores_intraday_clock_and_invalid_range_rejected():
    t=task(start_date='2026-10-15',end_date='2026-10-21',start_time='12:00:00',end_time='13:00:00',requested_fields=['close'])
    r,_=execute(t,[response([{'stck_bsop_date':'20261015','stck_clpr':'100'}],'output2')])
    assert r['history_rows'][0]['date']=='2026-10-15'
    with pytest.raises(ValueError):HistoryRequest(start_date='2026-10-21',end_date='2026-10-15')


def test_call_limit_is_partial_not_complete():
    t=task('investor',requested_fields=['foreign_net_buy_volume'])
    r,calls=execute(t,[response([{'stck_bsop_date':'20261021','frgn_ntby_qty':'1'}],'output2','M')],max_calls=1)
    assert r['status']=='partial' and len(calls)==1
    assert any('상한' in w for w in r['warnings'])


def test_missing_numeric_field_is_not_zero():
    t=task(start_date='2026-10-15',end_date='2026-10-21',requested_fields=['close'])
    r,_=execute(t,[response([{'stck_bsop_date':'20261021','stck_clpr':''}],'output2')])
    assert r['status']=='partial' and r['history_rows'][0]['close'] is None


def test_minute_pagination_moves_datetime_cursor():
    onto=load(ROOT)
    onto.capabilities['kis.inquire_time_dailychartprice']['history']['page_limit']=2
    t=task(series='minute',start_date='2026-10-20',end_date='2026-10-21',start_time='15:29:00',end_time='09:01:00',requested_fields=['price'])
    r,calls=execute(t,[response([{'stck_bsop_date':'20261021','stck_cntg_hour':'090100','stck_prpr':'101'},
                               {'stck_bsop_date':'20261021','stck_cntg_hour':'090000','stck_prpr':'100'}],'output2'),
                       response([{'stck_bsop_date':'20261020','stck_cntg_hour':'152900','stck_prpr':'99'}],'output2')],onto=onto)
    assert calls[1][1]['params']['FID_INPUT_DATE_1']=='20261021'
    assert calls[1][1]['params']['FID_INPUT_HOUR_1']=='085959'
    assert len(r['history_rows'])==3


