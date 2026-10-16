"""사업 근거를 읽고 조건부 영향을 작성하는 계약/수집/검증 회귀 테스트. 유료 호출 없음."""
import json
from pathlib import Path
import pytest
from app.schemas import Claim, Reasoning, Request
from app.models import Draft
from app.providers import SampleProvider
from app.graph import run
from app.analysis_quality import review_analysis
from app.evaluation import remove_unsupported_numbers
from app.text import disclosure_excerpt
from app.harness import Limits
from app.news_body import trusted_article, article_excerpt
from app.dart import DartClient
from app.settings import DataLimits
from test_step2 import FixtureHttp, zip_bytes


def point(**changes):
    values = dict(basis='신규 공급 계약 체결 사실이 공시와 뉴스에 공개되어 있다.',
                  impact='계약 물량이 실제 납품으로 이어지면 생산 설비 활용과 매출 기반이 확대될 수 있다.',
                  counterpoint='계약의 실제 이행 일정과 추가 원가 부담은 확보 자료로 확인되지 않는다.',
                  condition='후속 실적에서 계약 관련 납품이 반영되고 비용 부담이 늘지 않는지 확인한다.')
    values.update(changes)
    return Claim(text='공급 계약의 실적 전환', kind='interpretation', source_ids=['N1', 'D1'], reasoning=Reasoning(**values))


def test_reasoning_cannot_hide_unverified_numbers_outside_claim_text():
    claim=point(impact='확인되지 않은 매출액 987654321억원이 발생할 것으로 추정한다.')
    assert '987654321' in claim.text
    draft, removed=remove_unsupported_numbers(Draft(positives=[claim]), SampleProvider().documents, [])
    assert removed==1 and draft.positives==[]


def test_paid_quality_gate_rejects_financial_copy_and_retains_conditional_analysis(tmp_path):
    class Analytical:
        paid=True
        requires_reasoning=True
        def write(self,*args):
            return Draft(positives=[Claim(text='매출액이 증가했다.',kind='fact',source_ids=['F2026R']), point()],
                         risks=[point(impact='계약 납품이 지연되면 생산 계획과 실제 매출 반영 시점이 어긋날 수 있다.')])
    result=run(Request(company='데모전자',as_of='2026-10-06'),tmp_path,model=Analytical())
    report=result['report']
    assert len(report.positives)==len(report.risks)==1
    assert report.positives[0].reasoning and '확인할 조건:' in report.positives[0].text
    audit=json.loads(Path(result['review_path']).read_text(encoding='utf-8'))
    assert len(audit['draft_before_numeric_filter']['positives'])==2
    assert audit['analysis_structure_decisions'][0]['reason_codes']==['analysis_chain_missing']
    assert report.execution.llm_calls==1


def test_title_only_sources_and_empty_reasoning_not_accepted():
    docs=SampleProvider().documents
    for d in docs:
        d.coverage='title'
    draft=Draft(risks=[point()])
    decisions=review_analysis(draft,docs)
    assert not draft.risks and 'no_readable_cited_evidence' in decisions[0]['reason_codes']


def test_disclosure_reads_business_investment_and_risk_beyond_cover():
    raw='<DOCUMENT><P>표지와 목차</P>'+('<P>공시 표지 설명입니다.</P>'*300)
    raw+='<TITLE>사업의 개요</TITLE><P>당사는 반도체 제품을 생산합니다. 고객 수요와 제품 경쟁이 중요합니다.</P>'*12
    raw+='<TITLE>생산능력 및 시설투자</TITLE><P>당사는 신규 시설투자를 진행하고 있으며 생산능력을 확대하고 있습니다.</P>'*12
    raw+='<TITLE>시장위험과 위험관리</TITLE><P>당사는 제품 가격 변동과 환위험에 노출되어 있습니다. 가격 변동은 수익에 영향을 미칩니다.</P>'*12
    raw+='<TITLE>현금흐름</TITLE><P>당사는 투자 지출과 차입금의 상환 일정을 관리합니다.</P>'*12+'</DOCUMENT>'
    excerpt=disclosure_excerpt(raw,2400)
    assert len(excerpt)<=2400
    for phrase in ('반도체 제품', '시설투자', '환위험', '차입금', '중간 생략'):
        assert phrase in excerpt
    assert '공시 표지 설명' not in excerpt


def test_disclosure_multiline_styles_are_never_evidence():
    raw='<style>\n.xforms { color: red; }\nSECRET_STYLE\n</style><P>실적 공시 본문입니다.</P>'
    assert disclosure_excerpt(raw,6000)=='실적 공시 본문입니다.'


def test_product_research_uses_disclosed_product_and_bounds_new_documents(monkeypatch):
    from app.live_provider import LiveProvider
    monkeypatch.setenv('FINANCE_DART_API_KEY','fixture')
    provider=LiveProvider(transport=FixtureHttp())
    provider.company={'name':'데모전자','code':'900001'}
    disclosure=next(d for d in SampleProvider().documents if d.source_id=='D1').model_copy(deep=True)
    disclosure.content='당사 주요 제품은 HBM이며 HBM 공급을 추진합니다.'
    disclosure.provider='opendart'
    disclosure.title='반기보고서'
    queries=[]
    class News:
        warnings=[]
        def fetch(self,company,request,query=None):
            queries.append(query)
            return [next(d for d in SampleProvider().documents if d.source_id=='N1').model_copy(
                update={'source_id':f'RESEARCH-{i}','title':'데모전자 HBM 생산'}) for i in range(8)]
        def enrich(self,docs,request):return docs
    provider.news=News()
    req=Request(company='900001',as_of='2026-10-06')
    assert len(provider.research_news(req,'900001',[disclosure]))==1  # 같은 사건의 제목 중복 제거
    assert queries==['HBM']
    disclosure.content='제품에 관한 내용이 없는 보고서'
    assert not provider.research_news(req,'900001',[disclosure])
    assert len(queries)==1


def test_regular_report_body_prioritized_above_buyback_title():
    class Http(FixtureHttp):
        def json(self,url,params=None,headers=None):
            return {'status':'000','total_page':1,'list':[
                {'rcept_no':'20250815000001','rcept_dt':'20250815','report_nm':'주요사항보고서(자기주식취득결정)'},
                {'rcept_no':'20250814000001','rcept_dt':'20250814','report_nm':'반기보고서 (2025.06)'}]}
    dart=DartClient('fixture',Http(),DataLimits(bodies=1))
    docs=dart.disclosures({'corp_code':'fixture','code':'005930'},Request(company='005930',as_of='2025-08-15'))
    assert docs[0].title.startswith('반기보고서') and docs[0].coverage=='body'
    assert docs[1].coverage=='title'


@pytest.mark.parametrize('url', ['https://evil.invalid/article/001/123', 'http://n.news.naver.com/article/001/123',
    'https://n.news.naver.com@127.0.0.1/article/001/123', 'https://n.news.naver.com:8000/article/001/123',
    'https://n.news.naver.com/redirect?url=http://127.0.0.1'])
def test_news_fetch_only_known_article_paths(url):
    assert not trusted_article(url)


def test_news_reads_identified_body_and_checks_revision_date():
    source=next(d for d in SampleProvider().documents if d.source_id=='N1')
    day=source.published_at.date()
    article=(f'<meta property="article:published_time" content="{day}T10:00:00+09:00">'
             '<nav>관련 없는 메뉴</nav><div id="dic_area">'+('신규 계약과 생산 확대 내용입니다. '*30)+
             '<script>악성 메뉴</script></div><footer>관련 없는 하단</footer>')
    body=article_excerpt(article.encode(),source,day)
    assert body and '계약' in body and '메뉴' not in body and '하단' not in body
    article += '<meta property="article:modified_time" content="2030-01-01T10:00:00+09:00">'
    assert article_excerpt(article.encode(),source,day) is None
    assert trusted_article('https://n.news.naver.com/mnews/article/001/123')


def test_analysis_budgets_respect_explicit_user_caps(monkeypatch):
    monkeypatch.delenv('FINANCE_MAX_EVIDENCE_CHARS',raising=False)
    monkeypatch.delenv('FINANCE_MAX_SECONDS',raising=False)
    assert Limits.from_env(writer='bedrock').evidence_chars==24000
    assert Limits.from_env(writer='template').evidence_chars==12000
    monkeypatch.setenv('FINANCE_MAX_EVIDENCE_CHARS','8000')
    monkeypatch.setenv('FINANCE_MAX_SECONDS','60')
    assert Limits.from_env(writer='bedrock').evidence_chars==8000
    assert Limits.from_env(writer='bedrock').seconds==60


def test_bedrock_contract_converts_business_reasoning_and_retains_exact_quote():
    from app.models import BedrockDraft, AnalysisPoint, NarrativeClaim
    source=next(d for d in SampleProvider().documents if d.source_id=='D1')
    p=point()
    values=p.reasoning.model_dump(exclude={'evidence_quote'})
    item=AnalysisPoint(title='계약의 실적 전환',source_ids=['D1'],evidence_quote=source.content,**values)
    structured=BedrockDraft(summary=[NarrativeClaim(text='계약의 이행 조건이 핵심이다.',kind='interpretation',source_ids=['D1'])],
                            issues=[],positives=[item],risks=[item],watch_items=['실제 납품이 지연되는지 확인한다.'])
    draft=structured.to_draft()
    assert draft.summary[0].reasoning is None
    assert draft.risks[0].heading=='계약의 실적 전환'
    assert all(d['decision']=='accepted' for d in review_analysis(draft,[source],require_quotes=True))
    from app.research import locate_excerpt
    span=locate_excerpt(draft.risks[0],source)
    assert span.text==source.content and span.start==0
    draft.risks[0].reasoning.evidence_quote='원문에 없는 주장을 실제로 공시한 것처럼 인용한다.'
    decisions=review_analysis(draft,[source],require_quotes=True)
    assert draft.risks==[] and 'verbatim_evidence_quote_missing' in decisions[-1]['reason_codes']


def test_market_news_filtered_without_removing_business_announcement():
    from app.research import business_candidates
    source=next(d for d in SampleProvider().documents if d.source_id=='N1')
    market=source.model_copy(update={'source_id':'MARKET','title':'삼성전자 실적에도 SK하이닉스 급락'})
    business=source.model_copy(update={'source_id':'BUSINESS','title':'SK하이닉스 HBM 증설에 주가 상승'})
    selected,excluded=business_candidates([market,business])
    assert [d.source_id for d in selected]==['BUSINESS']
    assert excluded==[{'source_id':'MARKET','reason':'market_news_without_company_business_event'}]


def test_claim_heading_cannot_bypass_numeric_validation():
    c=point()
    c.heading='검증되지 않은 매출액 987654321억원'
    draft,removed=remove_unsupported_numbers(Draft(positives=[c]),SampleProvider().documents,[])
    assert removed==1 and not draft.positives


def test_profit_after_delta_and_revenue_share_table_without_metric_swaps():
    from app.evaluation import numeric_issues
    source=next(d for d in SampleProvider().documents if d.source_id=='D1').model_copy(deep=True)
    source.content=('2분기 영업이익은 전분기 대비 22.9조원 증가한 60.5조원을 기록하였다.\n'
                    '매출액\n매출액 비중\n주요 제품\n반도체 부문\n131,895,033\n100.0%\nDRAM, NAND')
    for text in ('2분기 영업이익은 60.5조원이다.', '사업부문 매출 100%가 반도체 부문에 집중되어 있다.'):
        assert numeric_issues(Claim(text=text,kind='fact',source_ids=['D1']),[source],[])==(set(),[])
    for text in ('매출액은 60.5조원이다.', '매출이 100% 증가했다.', '영업이익은 100% 증가했다.',
                 '사업부문 매출 90%가 반도체 부문에 집중되어 있다.'):
        absent,wrong=numeric_issues(Claim(text=text,kind='fact',source_ids=['D1']),[source],[])
        assert absent or wrong


def test_primary_business_gate_is_rechecked_after_numeric_rejection(tmp_path):
    provider=SampleProvider()
    primary=next(d for d in provider.documents if d.source_id=='D1')
    primary.title='반기보고서 (2026.06)'
    secondary=next(d for d in provider.documents if d.source_id=='N1')
    p1=point(impact='근거 없는 계약 금액 987654321억원이 전사 이익으로 반영될 수 있다.')
    p1.source_ids=['D1']
    p1.reasoning.evidence_quote=primary.content
    p2=point()
    p2.source_ids=['N1']
    p2.reasoning.evidence_quote=secondary.content
    class Model:
        requires_reasoning=True
        requires_reasoning_quote=True
        def write(self,*args):return Draft(risks=[p1,p2])
    result=run(Request(company='데모전자',as_of='2026-10-06'),tmp_path,provider=provider,model=Model())
    assert not result['report'].risks and result['report'].analysis_status.risks=='filtered_out'
    audit=json.loads(Path(result['review_path']).read_text(encoding='utf-8'))
    assert any('primary_business_analysis_missing' in d['reason_codes'] for d in audit['final_analysis_structure_decisions'])
