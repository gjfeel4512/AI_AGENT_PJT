import pytest
from app.indicators import snapshot, compare_indicators, collect_indicators
from app.schemas import Request
from app.dart import DartClient
from app.settings import DataLimits

REQ=Request(company='900001',as_of='2026-10-13')

def row(name,value,statement='IS',year=2026,q=2,receipt='20260814000001'):
    return dict(account_nm=name,account_id='custom',sj_div=statement,currency='KRW',rcept_no=receipt,
                bsns_year=str(year),reprt_code={1:'11013',2:'11012',3:'11014',4:'11011'}[q],
                thstrm_amount=str(value),thstrm_add_amount=str(value*2))

def values(rows,year=2026,q=2):
    items,docs=snapshot(rows,REQ,'900001',year,q,'별도')
    return {i.metric:i for i in items},docs

def test_cumulative_stock_missing_and_explicit_zero():
    rows=[row('매출액',10000000000),row('영업이익',1000000000),row('영업활동현금흐름',3000000000,'CF'),
          row('단기차입금',1000000000,'BS'),row('장기차입금',2000000000,'BS')]
    v,docs=values(rows)
    assert v['매출액'].value==200 and v['영업이익률'].value==10
    assert v['영업현금흐름'].value==30 and v['영업현금흐름'].period=='누적'
    assert v['단기차입금'].value==10 and v['단기차입금'].period=='기말'
    assert v['차입금 합계(사채·리스 제외)'].value is None
    assert v['감가상각비'].status=='unavailable' and len(docs)==1
    v,_=values(rows+[row('유동성장기차입금',0,'BS')])
    assert v['차입금 합계(사채·리스 제외)'].value==30
    assert v['유동성장기차입금'].status=='confirmed'

@pytest.mark.parametrize('change',[{'rcept_no':'20261014000001'},{'currency':'USD'},{'fs_div':'CFS'},
                                  {'bsns_year':'2025'},{'reprt_code':'11013'}])
def test_future_currency_basis_period(change):
    r=row('매출액',10000000000);r.update(change)
    v,docs=values([r])
    assert v['매출액'].value is None and not docs

def test_no_cumulative_guess_or_conflicting_account_selection():
    r=row('매출액',10000000000);r.pop('thstrm_add_amount')
    v,_=values([r]);assert v['매출액'].status=='unavailable'
    v,_=values([row('매출액',10),row('매출액',20)])
    assert v['매출액'].status=='unavailable'
    v,_=values([row('매출액',0),row('영업이익',100000000)])
    assert v['영업이익률'].status=='not_comparable'

def test_same_period_yoy_and_percentage_points():
    now,_=values([row('매출액',12000000000),row('영업이익',1200000000)])
    old,_=values([row('매출액',10000000000,year=2025,receipt='20250814000001'),
                  row('영업이익',500000000,year=2025,receipt='20250814000001')],2025)
    compare_indicators([*now.values(),*old.values()])
    assert now['매출액'].yoy_percent==20
    assert '+5.00%p' in now['영업이익률'].comparison_note
    assert len(now['매출액'].source_ids)==2

def test_collector_cache_http_limit_and_missing_are_not_undisclosed():
    class Transport:
        calls=0
        limits=DataLimits(http_calls=20)
        def json(self,url,params):
            self.calls+=1
            y=params['bsns_year'];q={'11013':1,'11012':2,'11014':3,'11011':4}[params['reprt_code']]
            return {'status':'000','list':[row('매출액',10000000000,year=y,q=q)]}
    t=Transport();dart=DartClient('test',t)
    dart.indicator_periods[('900001',REQ.as_of)]=[(2026,2,{}),(2026,1,{}),(2025,4,{}),(2025,2,{})]
    key=('900001',REQ.as_of,2026,2,'별도')
    dart.indicator_raw[key]=[row('매출액',10000000000)]
    items,docs=collect_indicators(dart,{'code':'900001','corp_code':'fixture'},REQ)
    assert t.calls==3 and len(docs)==4
    assert next(i for i in items if i.metric=='가동률').status=='unavailable'
    t.calls=19;dart.indicator_raw={key:[row('매출액',10000000000)]}
    items,_=collect_indicators(dart,{'code':'900001','corp_code':'fixture'},REQ)
    assert t.calls==19 and any(i.status=='fetch_failed' for i in items)

def test_graph_source_retention_and_markdown(tmp_path):
    from app.retrieval import deduplicate
    from app.research import candidates
    from app.request_planner import ServiceRequest
    from app.providers import SampleProvider
    from app.models import TemplateModel
    from app.graph import run
    from app.output import markdown
    v,docs=values([row('매출액',10000000000),row('영업이익',1000000000)])
    periodic=docs[0].model_copy(update={'source_id':'periodic','provider':'opendart','content':'사업 설명'})
    assert len(deduplicate([periodic,*docs],collapse_events=False))==2
    req=ServiceRequest(company='900001',as_of='2026-10-13',focus=['financials'],disclosure_days=1)
    eligible,_=candidates(docs,req,'900001',['계약']);assert eligible==docs
    class Provider(SampleProvider):
        def collect_indicators(self,request,code): return list(v.values()),docs
    report=run(req,tmp_path,provider=Provider(),model=TemplateModel())['report']
    assert report.indicators and docs[0].source_id in {d.source_id for d in report.sources}
    assert '작성 시 확인한 재무 지표' in markdown(report)
    assert report.model_validate_json(report.model_dump_json()).indicators==report.indicators
