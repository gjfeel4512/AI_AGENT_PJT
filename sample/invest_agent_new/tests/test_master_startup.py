"""통신 대역으로 시작 순서·중단·코드 보존·명칭 모호성·페이징을 검증한다."""
from datetime import date
from pathlib import Path
from types import SimpleNamespace
import json
import os
import pytest

from master.auth_kis import KisAuth
from master.bootstrap import initialize_masters
from master.lookup import MasterIndex, read_master_files
from master.stock_code import MARKETS, parse_master
from master.upjong import parse_sector_master
from master.korea_trade_calendar import fetch_holidays, is_open, trade_date_for_settlement
from master.io_utils import read_csv, write_csv
from ontology import load
from api_models import ApiTask as Task, ApiPlan as Plan
from api_validation import validate_plan
from kis_planner import validate_kis_plan, KisPlan

ROOT = Path(__file__).resolve().parents[1]


def response(body, headers=None):
    return SimpleNamespace(json=lambda:body, raise_for_status=lambda:None, headers=headers or {})


def test_auth_refresh_once_then_header_reuse(capsys,tmp_path):
    calls=[]
    def post(url, **kw):
        calls.append(kw)
        return response({'access_token':f'test-private-{len(calls)}','expires_in':86400})
    auth=KisAuth('private-appkey','private-secret',session=SimpleNamespace(post=post),cache_path=tmp_path/'kis_token.json')
    auth.refresh()
    assert auth.headers('x')['authorization']=='Bearer test-private-1'
    assert auth.headers('y')['authorization']=='Bearer test-private-1'
    assert len(calls)==1 and calls[0]['timeout']==(10,30)
    auth.refresh()
    assert len(calls)==2
    output=capsys.readouterr().out
    assert '[KIS 토큰 · 신규 발급]' in output
    assert 'test-private-1' not in output and 'test-private-2' not in output
    assert '[KIS 토큰 · 메모리 재사용]' in output


def test_auth_reuses_original_file_cache_across_instances(tmp_path):
    import time
    path=tmp_path/'kis_token.json'
    path.write_text(json.dumps({'access_token':'original-private-token','expires_at':time.time()+3600}))
    def no_post(*a,**kw):raise AssertionError('유효한 캐시에서 재발급하면 안 됨')
    for _ in range(2):
        auth=KisAuth('key','secret',cache_path=path,session=SimpleNamespace(post=no_post))
        assert auth.get_access_token()=='original-private-token'
        assert auth.token_source=='file_cache'
        assert auth.headers('tr')['authorization']=='Bearer original-private-token'


@pytest.mark.parametrize('cache',['missing','expired','broken','wrong_key'])
def test_auth_issues_only_when_cache_not_usable(tmp_path,cache):
    import time
    path=tmp_path/'kis_token.json';calls=[]
    if cache=='broken':path.write_text('{')
    elif cache!='missing':
        path.write_text(json.dumps({'access_token':'old','expires_at':time.time()+(3600 if cache=='wrong_key' else -1),
                                    **({'key_id':'another-key'} if cache=='wrong_key' else {})}))
    def post(*args,**kw):
        calls.append(True)
        return response({'access_token':'new-private-token','expires_in':86400})
    session=SimpleNamespace(post=post)
    auth=KisAuth('key','secret',session=session,cache_path=path)
    assert auth.get_access_token()=='new-private-token' and auth.token_source=='issued'
    restarted=KisAuth('key','secret',session=session,cache_path=path)
    assert restarted.get_access_token()=='new-private-token' and restarted.token_source=='file_cache'
    assert len(calls)==1
    if os.name != 'nt':  # POSIX mode bits do not represent Windows ACLs.
        assert path.stat().st_mode & 0o777==0o600


def test_csv_string_codes_and_ambiguity(tmp_path):
    rows=parse_sector_master('99999       \n00001종합    \n44003KRX 반도체    \nTT000ETF    \n'.encode('cp949'))
    write_csv(tmp_path/'upjong.csv',rows,['구분','업종코드','업종명'])
    assert read_csv(tmp_path/'upjong.csv')[0]['업종코드']=='0001'
    assert len(rows)==3
    index=MasterIndex([], [{'name':'KRX 반도체','sector_code':'4003'},
                           {'name':'코스피 반도체','sector_code':'0099'}])
    assert index.search('반도체','sector')['total']==2
    with pytest.raises(ValueError): index.resolve('반도체','sector')
    assert index.resolve('KRX 반도체','sector')['sector_code']=='4003'


def test_stock_fixed_width_preserves_zero_and_newlines():
    spec=MARKETS['kospi']
    values={name:'' for name in spec['part2_columns']}
    values.update({'그룹코드':'ST','상장일자':'19750611'})
    suffix=''.join(values[name].ljust(width) for width,name in zip(spec['field_specs'],spec['part2_columns']))
    line='005930'.ljust(9)+'KR7005930003'+'삼성전자'.ljust(20)+suffix
    for ending in ('\n','\r\n',''):
        row=parse_master((line+ending).encode('cp949'),'kospi')[0]
        assert row['단축코드']=='005930' and row['한글명']=='삼성전자'
        assert row['시장']=='KOSPI' and row['그룹코드']=='ST'


def day(d, opened='Y'):
    return {'bass_dt':d,'wday_dvsn_cd':'02','bzdy_yn':'Y','tr_day_yn':'Y','opnd_yn':opened,'sttl_day_yn':'Y'}


def test_calendar_continuation_and_params():
    calls=[]
    pages=[response({'rt_cd':'0','output':[day('20260101')],'ctx_area_fk':'a  ','ctx_area_nk':'b  '},{'tr_cont':'M'}),
           response({'rt_cd':'0','output':[day('20260102')]},{'tr_cont':'D'})]
    def get(url,**kw):calls.append(kw);return pages.pop(0)
    auth=SimpleNamespace(headers=lambda tr,cont:{'tr_cont':cont})
    rows=fetch_holidays('20260101','20260102',auth=auth,session=SimpleNamespace(get=get),pause=0)
    assert len(rows)==2
    assert calls[0]['params']['BASS_DT']=='20260101' and 'json' not in calls[0]
    assert calls[1]['params']['CTX_AREA_FK']=='a' and calls[1]['headers']['tr_cont']=='N'


@pytest.mark.parametrize('mode',['repeat','truncated','limit','business_error'])
def test_calendar_incomplete_data_is_not_success(mode):
    def get(url, **kw):
        if mode=='business_error':return response({'rt_cd':'1','msg_cd':'test-error'})
        body={'rt_cd':'0','output':[day('20260101')],'ctx_area_fk':'a','ctx_area_nk':'b'}
        return response(body,{'tr_cont':'D' if mode=='truncated' else 'M'})
    with pytest.raises(RuntimeError):
        fetch_holidays('20260101','20260103',auth=SimpleNamespace(headers=lambda *a:{}),
            session=SimpleNamespace(get=get),max_pages=1 if mode=='limit' else 3,pause=0)


def test_startup_runs_all_and_failure_keeps_previous_set(tmp_path):
    events=[]
    auth=SimpleNamespace(get_access_token=lambda:events.append('token'),token_source='file_cache')
    def stock(path):
        events.append('stock')
        write_csv(path/'stocks.csv',[{'x':'ok'}],['x'])
        return 1
    def sector(path):
        events.append('sector')
        write_csv(path/'upjong.csv',[{'x':'ok'}],['x'])
        return 1
    def calendar(path,**kw):
        events.append('calendar')
        write_csv(path/'calendar.csv',[{'x':'ok'}],['x'])
        return 1
    initialize_masters(tmp_path,auth=auth,stock_fn=stock,sector_fn=sector,calendar_fn=calendar,force=True)
    assert events==['token','stock','sector','calendar']
    previous=(tmp_path/'master/stocks.csv').read_bytes()
    def fail(path,**kw):raise RuntimeError('조회 실패')
    with pytest.raises(RuntimeError):
        initialize_masters(tmp_path,auth=auth,stock_fn=stock,sector_fn=sector,calendar_fn=fail,force=True)
    assert (tmp_path/'master/stocks.csv').read_bytes()==previous
    assert (tmp_path/'master/ready.json').exists()


def test_missing_ready_marker_is_rejected(tmp_path):
    with pytest.raises(RuntimeError, match='준비'):
        read_master_files(tmp_path / 'empty')


def test_sector_code_from_csv_becomes_api_input():
    onto=load(ROOT)
    task=Task.model_validate({'id':'s','question':'KRX 반도체 지수','agent':'market','entity':'KRX 반도체',
        'target':'sector','provides':'price','period':{'text':'현재','kind':'realtime'}})
    validate_plan(Plan(tasks=[task]),onto)
    plan=KisPlan.model_validate({'reason':'CSV 업종 조회','calls':[{'api_id':'kis.inquire_index_price',
        'params':{'FID_COND_MRKT_DIV_CODE':'U','FID_INPUT_ISCD':'4003'}}]})
    validate_kis_plan(plan,task,onto)
    plan.calls[0].params['FID_INPUT_ISCD']='005930'
    with pytest.raises(ValueError):validate_kis_plan(plan,task,onto)


def test_empty_calendar_does_not_reload_and_lag_zero():
    with pytest.raises(LookupError): is_open('20260101',calendar={})
    cal={'20260101':day('20260101')}
    assert trade_date_for_settlement('20260101',cal,lag=0)=='20260101'
    with pytest.raises(ValueError):trade_date_for_settlement('20260101',cal,lag=-1)


def test_typo_suggests_master_name_without_resolving_unconfirmed_input():
    index=MasterIndex([
        {'name':'삼성전자','stock_code':'005930','aliases':'삼전'},
        {'name':'삼성전자우','stock_code':'005935','aliases':''},
        {'name':'SK하이닉스','stock_code':'000660','aliases':'닉스'}],[])
    result=index.search('삼선전자','stock')
    assert result['match_type']=='fuzzy'
    assert result['suggested_name']=='삼성전자'
    assert result['matches'][0]['stock_code']=='005930'
    # API 입력은 추천 후보를 본 모델이 지정한 정확한 이름으로만 확정한다.
    with pytest.raises(ValueError):index.resolve('삼선전자','stock')
    assert index.resolve(result['suggested_name'],'stock')['stock_code']=='005930'
    assert index.search('전혀없는종목','stock')['suggested_name'] is None


def test_typo_similar_candidates_do_not_get_arbitrary_suggestion():
    index=MasterIndex([{'name':'가나전자','stock_code':'1'}, {'name':'가다전자','stock_code':'2'}],[])
    result=index.search('가라전자','stock')
    assert result['total']==2 and result['suggested_name'] is None
