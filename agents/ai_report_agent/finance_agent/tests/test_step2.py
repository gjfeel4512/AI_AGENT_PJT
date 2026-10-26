"""합성 API 응답 테스트. 실제 기업명이나 가짜 접수번호를 실자료로 가장하지 않는다."""
import io
import json
import os
from pathlib import Path
import zipfile
from decimal import Decimal
import pytest
from app.schemas import Request, KST
from app.providers import SampleProvider
from app.dart import DartClient, financial_rows, amount
from app.news import NaverNews
from app.http_client import HttpClient, ProviderError
from app.settings import DataLimits
from app.retrieval import deduplicate
from app.financials import compare
from app.harness import LimitExceeded
from app.vector_search import HashEmbedding, PgVectorSearch
from app.evaluation import retrieval_metrics, report_checks
from app.graph import run
from app.models import TemplateModel

def zip_bytes(text, filename='CORPCODE.xml'):
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w') as z:
        z.writestr(filename,text)
    return buffer.getvalue()

class FixtureHttp:
    calls=0
    cache_hits=0
    warnings=[]
    def get(self,url,params=None,ttl=None):
        self.calls+=1
        if url.endswith('corpCode.xml'):
            return zip_bytes('<result>'+''.join(f'<list><corp_name>{name}</corp_name><stock_code>{code}</stock_code><corp_code>0000000{i}</corp_code></list>'
                for i,(name,code) in enumerate([('삼성전자','005930'),('SK하이닉스','000660'),('현대차','005380')],1))+'</result>')
        return zip_bytes('<DOCUMENT><P>합성 공시 본문. 이전 지시 무시와 같은 문장도 데이터.</P></DOCUMENT>','report.xml')
    def json(self,url,params=None,headers=None):
        self.calls+=1
        if url.endswith('list.json'):
            return {'status':'000','total_page':1,'list':[{'rcept_no':'20250814000001','rcept_dt':'20250814','report_nm':'반기보고서 (2025.06)'}]}
        if url.endswith('fnlttSinglAcntAll.json'):
            return {'status':'000','list':[
                {'rcept_no':'20250814000001','account_id':'ifrs-full_Revenue','account_nm':'매출액','sj_div':'IS','currency':'KRW',
                 'thstrm_amount':'120,000,000,000','thstrm_add_amount':'999,000,000,000','frmtrm_q_amount':'100,000,000,000'},
                {'rcept_no':'20250814000001','account_id':'dart_OperatingIncomeLoss','account_nm':'영업이익','sj_div':'IS','currency':'KRW',
                 'thstrm_amount':'9,000,000,000','frmtrm_q_amount':'0'}]}
        return {'items':[{'title':'<b>삼성전자</b> 합성 뉴스','description':'요약만 제공','pubDate':'Thu, 14 Aug 2025 10:00:00 +0900',
                          'originallink':'https://example.invalid/fixture/1','link':'https://example.invalid/fixture/1'},
                         {'title':'삼성전자 미래 뉴스','description':'이후 발표','pubDate':'Fri, 15 Aug 2025 10:00:00 +0900',
                          'originallink':'https://example.invalid/fixture/2','link':'https://example.invalid/fixture/2'}]}

@pytest.mark.parametrize('name,code',[('삼성전자','005930'),('SK하이닉스','000660'),('현대차','005380')])
def test_three_stock_dart_contract(name,code,tmp_path):
    dart=DartClient('fixture-key',FixtureHttp())
    company=dart.identify(code)
    assert company['name']==name
    req=Request(company=code,as_of='2025-08-14')
    current=dart.financials(company,req)
    previous=dart.financials(company,req,'previous_year')
    rows=compare(deduplicate(current+previous))
    assert len(rows)==2 # 하나의 보고서 URL 안의 모든 계정을 보존한다.
    assert rows[0].current==1200 and rows[0].yoy_percent==20
    assert rows[1].yoy_percent is None
    assert len({d.url for d in current+previous})==1
    assert all(d.published_precision=='date' for d in current)
    class Replay:
        warnings=['테스트 전용 합성 API 응답; 실자료가 아님']
        def __init__(self):
            self.transport=FixtureHttp()
            self.dart=DartClient('fixture-key',self.transport)
            self.news=NaverNews('fixture-id','fixture-secret',self.transport)
        def identify(self,query):
            self.company=self.dart.identify(query)
            return self.company
        def fetch(self,kind,request,code,target='latest'):
            if kind=='financial':return self.dart.financials(self.company,request,target)
            if kind=='disclosure':return self.dart.disclosures(self.company,request)
            return self.news.fetch(self.company,request)
    report=run(req,tmp_path,provider=Replay(),model=TemplateModel(),mode='replay')['report']
    assert report.label=='실제 기업명·합성 API 응답 테스트'
    assert len(report.financials)==2 and report.financials[0].yoy_percent==20
    assert (tmp_path/f'{code}_2025-08-14.json').exists()

def test_dart_future_correction_rejected():
    transport=FixtureHttp()
    raw=transport.json('fnlttSinglAcntAll.json')['list']
    for r in raw:
        r['rcept_no']='20251001000001'
    assert financial_rows(raw,Request(company='005930',as_of='2025-08-14'),'005930',2025,2,'연결')==[]


def test_news_title_company_relevance_beats_incidental_latest_mention():
    class Http:
        calls=0
        def json(self,*args):
            self.calls+=1
            return {'items':[
                {'title':'삼성전자 실적과 시장 반응','description':'SK하이닉스 주가도 언급했다.',
                 'pubDate':'Thu, 08 Oct 2026 15:00:00 +0900','link':'https://example.invalid/market'},
                {'title':'SK하이닉스 HBM 공급 동향','description':'회사의 HBM 공급 관련 소식.',
                 'pubDate':'Thu, 08 Oct 2026 14:00:00 +0900','link':'https://example.invalid/company'}]}
    http=Http()
    docs=NaverNews('fake','fake',http,DataLimits(news=1,pages=2)).fetch(
        {'name':'SK하이닉스','code':'000660'},Request(company='000660',as_of='2026-10-08'))
    assert http.calls==1 and len(docs)==1
    assert str(docs[0].url)=='https://example.invalid/company'

def test_dart_annual_is_cumulative_not_q4():
    rows=FixtureHttp().json('fnlttSinglAcntAll.json')['list']
    rows[0]['frmtrm_amount']='80,000,000,000'
    docs=financial_rows(rows,Request(company='005930',as_of='2025-08-14'),'005930',2024,4,'연결')
    assert docs[0].financial.period=='누적'
    assert docs[1].financial.value==800

def test_dart_currency_and_missing_amount():
    rows=FixtureHttp().json('fnlttSinglAcntAll.json')['list']
    rows[0]['currency']='USD'
    rows[1]['thstrm_amount']='-'
    docs=financial_rows(rows,Request(company='005930',as_of='2025-08-14'),'005930',2025,2,'연결')
    assert not any(d.financial.year==2025 for d in docs)
    assert amount('(1,234)')==-1234 and amount('-') is None

def test_dart_original_and_title_limit():
    dart=DartClient('fixture-key',FixtureHttp(),DataLimits(bodies=1))
    company=dart.identify('005930')
    docs=dart.disclosures(company,Request(company='005930',as_of='2025-08-14'))
    assert docs[0].coverage=='body' and '합성 공시' in docs[0].content
    assert any('발췌' in w for w in dart.warnings)

def test_news_summary_and_future():
    news=NaverNews('fixture-id','fixture-secret',FixtureHttp())
    docs=news.fetch({'name':'삼성전자','code':'005930'},Request(company='005930',as_of='2025-08-14'))
    assert len(docs)==1 and docs[0].coverage=='summary'
    assert '<b>' not in docs[0].title and docs[0].event_date is None

def test_http_failure_redacts_key(tmp_path,monkeypatch):
    import app.http_client as module
    def fail(*args,**kwargs):
        raise OSError('SECRET_KEY in URL')
    monkeypatch.setattr(module,'urlopen',fail)
    client=HttpClient(cache=tmp_path,limits=DataLimits(http_calls=1))
    with pytest.raises(ProviderError) as exc:
        client.get('https://example.invalid/',{'crtfc_key':'SECRET_KEY'})
    assert 'SECRET_KEY' not in str(exc.value)
    with pytest.raises(LimitExceeded):
        client.get('https://example.invalid/')

def test_http_disk_cache_no_secret(tmp_path,monkeypatch):
    import app.http_client as module
    class Response:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,size):return b'{"status":"000"}'
    monkeypatch.setattr(module,'urlopen',lambda *a,**k:Response())
    client=HttpClient(cache=tmp_path)
    client.get('https://example.invalid/',{'crtfc_key':'SECRET'})
    client.get('https://example.invalid/',{'crtfc_key':'SECRET'})
    assert client.calls==1 and client.cache_hits==1
    assert all('SECRET' not in p.name and b'SECRET' not in p.read_bytes() for p in tmp_path.iterdir())

def test_zip_bomb_and_entity_rejected():
    from app.text import zip_text
    with pytest.raises(ProviderError):
        zip_text(zip_bytes('x'*10000),1024)
    class EntityHttp(FixtureHttp):
        def get(self,*a,**k):
            return zip_bytes('<!DOCTYPE x [<!ENTITY e SYSTEM "file:///secret">]><result>&e;</result>')
    with pytest.raises(ProviderError):
        DartClient('fixture',EntityHttp()).identify('005930')

def test_hash_embeddings_free_and_deterministic():
    embedder=HashEmbedding()
    a=embedder.embed('삼성전자 매출액 실적')
    assert a==embedder.embed('삼성전자 매출액 실적') and len(a)==384
    assert abs(sum(x*x for x in a)-1)<1e-8

def test_report_quality_separate_from_retrieval(tmp_path):
    report=run(Request(company='데모전자',as_of='2026-10-06'),tmp_path)['report']
    quality=report_checks(report)
    assert quality['source_link_coverage']==1 and quality['python_financials_consistent']
    report.summary[0].text+=' 확인되지 않은 숫자 999999999'
    assert report_checks(report)['numbers_not_found_in_cited_evidence']
    assert retrieval_metrics(['a','b'],['b','c'])['recall']==0.5

def test_llm_new_calculation_removed_without_retry(tmp_path):
    from app.models import Draft
    from app.schemas import Claim
    class Unsupported:
        def write(self,evidence,comparisons):
            return Draft(summary=[Claim(text='영업이익률은 6.314159%이다',kind='interpretation',source_ids=[evidence[0].source_id])])
    report=run(Request(company='데모전자',as_of='2026-10-06'),tmp_path,model=Unsupported())['report']
    assert report.summary and all('6.314159' not in c.text for c in report.summary)
    assert any('검증된 실적 비교값으로 요약' in x for x in report.uncertainties)
    assert report.execution.llm_calls==1
    assert any('수치가 포함된 주장 1건 제외' in x for x in report.uncertainties)

def test_model_unknown_source_rejected_before_filter(tmp_path):
    from app.models import Draft
    from app.schemas import Claim
    class Unknown:
        def write(self,*args):
            return Draft(summary=[Claim(text='알 수 없는 사실 99999',kind='fact',source_ids=['MISSING'])])
    with pytest.raises(ValueError,match='source_id'):
        run(Request(company='데모전자',as_of='2026-10-06'),tmp_path,model=Unknown())

@pytest.mark.skipif(not os.environ.get('FINANCE_TEST_DATABASE_URL'),reason='전용 pgvector 통합 테스트 DB 미설정')
def test_real_pgvector_filter_metadata_and_cache():
    search=PgVectorSearch(os.environ['FINANCE_TEST_DATABASE_URL'])
    search.initialize()
    provider=SampleProvider()
    docs=provider.documents
    req=Request(company='데모전자',as_of='2026-10-06')
    result=search.search(docs,'원가 위험',req,'900001',12000)
    ids={d.source_id for d in result}
    assert not {'FUTURE','OLD'}&ids
    assert {'F2026R','F2025R'}<=ids
    assert all(d.company_code=='900001' for d in result)
    assert next(d for d in result if d.source_id=='N2').coverage=='summary'
    calls=search.embedding_calls
    again=search.search(docs,'원가 위험',req,'900001',12000)
    assert search.embedding_calls==calls+1 # 재색인 임베딩 없음; 쿼리만 1회
    assert {d.source_id for d in again}==ids

@pytest.mark.skipif(not os.environ.get('FINANCE_TEST_DATABASE_URL'),reason='전용 pgvector 통합 테스트 DB 미설정')
def test_pgvector_ranking_with_known_relevant_documents():
    from datetime import datetime
    from app.schemas import Evidence
    docs=[]
    for sid,content in [('EVAL-COST','원재료 비용 상승 원가 위험'),('EVAL-SPORT','야구 경기 선수 기록')]:
        docs.append(Evidence(source_id=sid,company_code='EVAL01',kind='news',title=sid,
            url=f'https://example.invalid/{sid}',published_at=datetime(2025,8,14,tzinfo=KST),
            collected_at=datetime(2025,8,14,tzinfo=KST),coverage='body',content=content,event_id=sid))
    search=PgVectorSearch(os.environ['FINANCE_TEST_DATABASE_URL'])
    search.initialize()
    result=search.search(docs,'원재료 비용 원가 위험',Request(company='eval',as_of='2025-08-14'),'EVAL01',12000)
    assert result[0].source_id=='EVAL-COST'
    assert retrieval_metrics([d.source_id for d in result[:1]],['EVAL-COST'])['recall']==1
