from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from fastapi.testclient import TestClient
from app.supervisor_input import SupervisorReportInput
from app.supplied_data import to_evidence
from app.annual_history import collect
from app.live_provider import LiveProvider
from app.request_planner import ServiceRequest
from app.graph import run
from app.models import TemplateModel
from app.providers import SampleProvider
from app.service import create_app
from app.publication import customer_report,customer_markdown
from app.schemas import Request


def source(year):
    return dict(source_id='DART-'+str(year),url='https://dart.fss.or.kr/dsaf001/main.do?rcpNo='+str(year+1)+'0315000001',
                provider='team-db',published_at=str(year+1)+'-03-15T00:00:00+09:00')


def upstream(code='900001'):
    rows=[dict(company_code=code,financial=dict(metric=m,value=str((y-2020)*100000000),
        unit='원',basis='연결',year=y,quarter=4,period='누적'),source=source(y))
        for y in range(2021,2026) for m in ('매출액','영업이익','당기순이익')]
    market=dict(company_code=code,metric='현재가',value='70000',unit='원',observed_at='2026-10-22T14:00:00+09:00',
                source=dict(source_id='KIS1',url='https://openapi.koreainvestment.com/',provider='kis',
                            published_at='2026-10-22T14:00:01+09:00'))
    return [dict(task_id='f1',service='financial',status='ok',financials=rows),
            dict(task_id='a1',service='api',status='ok',market_values=[market])]


def contract(code='900001'):
    return SupervisorReportInput(request_id='upstream-request-001',task_id='r1',company=code,
        as_of='2026-10-22',prompt='리포트 생성',upstream=upstream(code))


def test_complete_history_skips_both_db_and_dart_and_preserves_units():
    supplied=to_evidence(contract().upstream)
    def forbidden(*args,**kwargs): raise AssertionError('complete supplied data must not fetch')
    dart=SimpleNamespace(json=forbidden,warnings=[])
    docs=collect(dart,{'code':'900001','corp_code':'00000001'},Request(company='900001',as_of='2026-10-22'),
        reader=forbidden,supplied=supplied)
    assert len(docs)==15 and all(d.financial.unit=='원' for d in docs)
    assert docs[-1].financial.value==500000000


def test_partial_history_preserves_given_value_and_fetches_only_missing_year():
    supplied=to_evidence(contract().upstream)
    supplied=[s for s in supplied if not s.financial or not (s.financial.year==2025 and s.financial.metric=='당기순이익')]
    calls=[]
    def fetch(endpoint,**kwargs):
        calls.append(kwargs)
        return {'list':[dict(sj_div='IS',account_id='ifrs-full_ProfitLoss',currency='KRW',
            rcept_no='20260315000001',thstrm_amount='-100000000')]}
    docs=collect(SimpleNamespace(json=fetch,warnings=[]),{'code':'900001','corp_code':'00000001'},
        Request(company='900001',as_of='2026-10-22'),reader=lambda *_:[],supplied=supplied)
    assert [c['bsns_year'] for c in calls]==[2025]
    assert docs[-1].financial.value==-1 and docs[-1].financial.unit=='억원'
    assert docs[-2].financial.unit=='원'


def test_provider_does_not_requery_complete_supplied_financials(monkeypatch):
    monkeypatch.setenv('FINANCE_DART_API_KEY','fixture')
    provider=LiveProvider(upstream=contract().upstream)
    provider.company={'code':'900001','corp_code':'00000001','name':'데모전자'}
    def forbidden(*a,**kw): raise AssertionError('no financial HTTP or DB needed')
    monkeypatch.setattr(provider.dart,'json',forbidden)
    monkeypatch.setattr(provider.dart,'financials',forbidden)
    monkeypatch.setattr('app.annual_history.read_team_cache',forbidden)
    req=ServiceRequest(company='900001',as_of='2026-10-22')
    assert len(provider.fetch('financial',req,'900001'))==3
    assert len(provider.fetch('financial',req,'900001','previous_year'))==3


def test_api_worker_boundary_and_result_preserve_supplied_sources(tmp_path):
    received=[]
    def runner(request,directory):
        # Same serialized boundary as service_execution -> worker.
        request=ServiceRequest.model_validate_json(request.model_dump_json())
        received.append(request)
        sources=to_evidence(request.upstream)
        class Provider(SampleProvider):
            def financial_history_sources(self,code,as_of): return [s for s in sources if s.financial]
            def supplied_report_sources(self): return sources
        return run(request,directory,provider=Provider(),model=TemplateModel(),mode='live')
    client=TestClient(create_app(tmp_path,runner=runner))
    body=contract().model_dump(mode='json')
    response=client.post('/integration/reports',json=body)
    assert response.status_code==201
    result=response.json()['report']
    assert len(received[0].upstream)==2
    assert len(result['financial_history'])==5
    assert result['market_data'][0]['value']=='70000'
    ids={s['source_id'] for s in result['sources']}
    assert all(set(v['source_ids'])<=ids for row in result['financial_history'] for v in row['values'])
    assert set(result['market_data'][0]['source_ids'])<=ids
    assert '70000' in customer_markdown(response.json()) or '70,000' in customer_markdown(response.json())
    assert client.post('/integration/reports',json=body).json()['reused']
    changed=body.copy();changed['upstream']=[]
    assert client.post('/integration/reports',json=changed).status_code==409


def test_quarterly_gaps_only_fill_matching_period_and_keep_supplied_value(monkeypatch):
    monkeypatch.setenv('FINANCE_DART_API_KEY','fixture')
    data=upstream('900001')[:1]
    # Supply one latest quarter field, keeping annual history complete as well.
    item=dict(company_code='900001',financial=dict(metric='매출액',value='123',unit='억원',
        basis='연결',year=2026,quarter=2,period='분기'),source=dict(source_id='quarter',
        url='https://dart.fss.or.kr/',provider='team-db',published_at='2026-08-15T00:00:00+09:00'))
    data[0]['financials'].append(item)
    req=SupervisorReportInput(request_id='quarter-request-01',task_id='r1',company='900001',
        as_of='2026-10-22',prompt='실적 리포트',upstream=data)
    provider=LiveProvider(upstream=req.upstream)
    provider.company={'code':'900001','corp_code':'00000001','name':'데모전자'}
    calls=[]
    def fetch(endpoint,**kwargs):
        calls.append(kwargs)
        return {'list':[dict(sj_div='IS',account_id=key,currency='KRW',rcept_no='20260815000001',
            thstrm_amount=value,fs_div='CFS',reprt_code='11012',bsns_year='2026') for key,value in
            [('ifrs-full_Revenue','99900000000'),('dart_OperatingIncomeLoss','-100000000'),('ifrs-full_ProfitLoss','0')]]}
    monkeypatch.setattr(provider.dart,'json',fetch)
    request=ServiceRequest(company='900001',as_of='2026-10-22')
    docs=provider.fetch('financial',request,'900001')
    values={d.financial.metric:d.financial.value for d in docs}
    assert values=={'매출액':Decimal('123'),'영업이익':Decimal('-1'),'당기순이익':Decimal('0')}
    assert len(calls)==1 and calls[0]['bsns_year']==2026 and calls[0]['reprt_code']=='11012'
    provider.fetch('financial',request,'900001')
    assert len(calls)==1
