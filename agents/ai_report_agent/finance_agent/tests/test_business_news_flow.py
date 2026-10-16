from app.business_news import search_queries,diverse_news
from app.business_research import build_dossier
from app.live_provider import LiveProvider
from app.dart import DartClient
from app.schemas import Request
from app.settings import DataLimits
from app.providers import SampleProvider
from test_business_research import official,REQ
from test_step2 import zip_bytes


def test_official_products_drive_separate_queries_for_unknown_company(monkeypatch):
    monkeypatch.setenv('FINANCE_DART_API_KEY','fixture')
    d=official('당사는 HBM4 메모리를 생산합니다. 당사 파운드리 사업부는 반도체를 생산합니다. 당사는 스마트폰을 판매합니다.')
    class Http:
        limits=DataLimits()
        calls=0
    provider=LiveProvider(Http());provider.company={'code':d.company_code,'name':'데모전자'}
    class News:
        limits=DataLimits(news=3)
        warnings=[]
        queries=[]
        def fetch(self,c,r,query):
            self.queries.append(query)
            term={'HBM':'HBM4','파운드리 가동률':'파운드리','스마트폰 원가 판매':'스마트폰'}[query]
            return [d.model_copy(update={'source_id':query+str(i),'kind':'news','provider':'naver',
                'title':f'데모전자 {term} 공급 변화','event_id':query,'content':f'{term} 공급과 출하 현황을 발표했다.'}) for i in range(3)]
        def enrich(self,docs,r):return docs
    provider.news=News()
    selected=provider.research_news(REQ,d.company_code,[d])
    assert provider.news.queries==['HBM','파운드리 가동률','스마트폰 원가 판매']
    assert len(selected)==3 and all(any(term in x.title for x in selected) for term in ('HBM4','파운드리','스마트폰'))
    assert len(provider.business_news_audit)==3
    assert not provider.research_news(REQ,d.company_code,[d])  # 실행 내 동일 사업 재검색 차단


def test_no_business_inference_from_title_only_or_downstream():
    d=official('당사는 반도체 소재를 생산하며 HBM 고객사를 보유합니다.')
    assert not search_queries(build_dossier([d],REQ,d.company_code))


def test_memory_search_prefers_disclosed_hbm_over_broad_overview():
    d=official('당사는 DRAM 메모리를 생산합니다. 또한 HBM4 공급을 확대합니다.')
    assert search_queries(build_dossier([d],REQ,d.company_code))[0]['query']=='HBM'
    d=official('당사는 HBM4를 생산합니다.',coverage='title')
    assert not search_queries(build_dossier([d],REQ,d.company_code))


def test_periodic_body_has_priority_even_after_earnings_fill_slots():
    class Http:
        receipts=[]
        def get(self,url,params):
            self.receipts.append(params['rcept_no'])
            return zip_bytes('<P>당사는 HBM 메모리를 생산합니다.</P>','report.xml')
    client=DartClient('fixture',Http(),DataLimits(bodies=1,disclosures=3))
    rows=[{'report_nm':'연결재무제표기준영업(잠정)실적(공정공시)','rcept_dt':'20261006','rcept_no':str(i)} for i in range(3)]
    rows.append({'report_nm':'반기보고서 (2026.06)','rcept_dt':'20260814','rcept_no':'periodic'})
    client.listings=lambda *args:rows
    docs=client.disclosures({'code':'900001','corp_code':'fixture'},REQ)
    assert client.transport.receipts==['periodic']
    assert len(docs)==3 and next(d for d in docs if d.source_id=='DART-periodic').coverage=='body'


def test_collect_gets_disclosures_before_business_news_and_model(tmp_path):
    from app.graph import run
    from app.models import MockModel
    from app.harness import Limits
    class Provider(SampleProvider):
        calls=[]
        def prepare_analysis(self):pass
        def fetch(self,kind,*args,**kwargs):
            self.calls.append(kind)
            return super().fetch(kind,*args,**kwargs)
        def research_news(self,request,code,docs):
            assert any(d.kind=='disclosure' for d in docs)
            assert 'news' not in self.calls
            self.calls.append('business_news')
            return []
    class PaidMock(MockModel):paid=True
    provider=Provider()
    run(REQ,tmp_path,provider=provider,model=PaidMock(),limits=Limits())
    assert provider.calls[:4]==['disclosure','financial','business_news','news']


def test_business_news_ranking_avoids_stock_flow_and_promotion_first():
    from app.business_news import rank_area_news
    d=official('HBM4 공급 소식')
    documents=[d.model_copy(update={'source_id':str(i),'title':title}) for i,title in enumerate((
        '데모전자 외국인 지분율 하락', '데모전자 HBM4 공급 확대', '데모전자 어워드 수상'))]
    assert rank_area_news(documents,'memory')[0].title=='데모전자 HBM4 공급 확대'


def test_business_search_budget_is_reported_not_silently_ignored(monkeypatch):
    monkeypatch.setenv('FINANCE_DART_API_KEY','fixture')
    class Http:
        limits=DataLimits(http_calls=2)
        calls=0
    provider=LiveProvider(Http());provider.company={'code':'900001','name':'데모전자'}
    class News:
        limits=DataLimits()
        warnings=[]
        def fetch(self,*args,**kwargs):raise AssertionError('예약된 HTTP 여유를 쓰면 안 됨')
        def enrich(self,docs,request):return docs
    provider.news=News()
    assert not provider.research_news(REQ,'900001',[official('당사는 HBM을 생산합니다.')])
    assert provider.business_news_audit[0]['status']=='not_searched'
    assert provider.business_news_audit[0]['reason']=='search_or_http_budget'
