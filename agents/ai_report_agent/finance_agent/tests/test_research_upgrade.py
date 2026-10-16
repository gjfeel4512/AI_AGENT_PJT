"""요청별 검색, 제한된 추가 조회, 사건/구절 보존을 실제 무료 그래프로 검증."""
import json
import socket
from datetime import timedelta
from pathlib import Path
import pytest
from pydantic import ValidationError, HttpUrl
from fastapi.testclient import TestClient
from app.graph import run
from app.harness import Limits, LimitExceeded
from app.models import MockModel, Draft
from app.providers import SampleProvider
from app.request_planner import ServiceRequest, plan, FocusedModel
from app.schemas import Claim, Report
from app.research import group_events, locate_excerpt
from app.retrieval import LocalSearch
from app.service import create_app
from app.paid_execution import RecordedPaidModel
from steps.research_evaluate import evaluate, ROOT


def request(prompt='데모전자 계약 뉴스를 정리해줘.'):
    return plan(ServiceRequest(company='데모전자',as_of='2026-10-06',prompt=prompt))


def test_fixed_gold_queries_and_abstention_offline(tmp_path,monkeypatch):
    monkeypatch.setattr(socket.socket,'connect',lambda *args:pytest.fail('검색 평가 네트워크 금지'))
    result=evaluate(directory=tmp_path)
    assert result['passed']==result['case_count']==10
    assert result['mean_precision']==result['mean_recall']==1
    assert result['paid_calls']==result['http_calls']==0
    bad=json.loads((ROOT/'data/research_cases.json').read_text(encoding='utf-8'))
    bad['cases'][0]['nonfinancial_ids']=['UNKNOWN']
    with pytest.raises(ValueError,match='정답 출처'):
        evaluate(bad,tmp_path/'bad')
    wrong=json.loads((ROOT/'data/research_cases.json').read_text(encoding='utf-8'))
    wrong['cases']=wrong['cases'][:1]
    wrong['cases'][0]['status']='abstained'
    assert evaluate(wrong,tmp_path/'wrong')['passed']==0


def test_request_reaches_actual_service_worker_and_reuses(tmp_path):
    client=TestClient(create_app(tmp_path))
    payload=request().model_dump(mode='json')
    response=client.post('/reports',json=payload,headers={'Idempotency-Key':'topic-contract'})
    assert response.status_code==201,response.text
    data=response.json()
    report=data['report']
    assert report['retrieval']['topics']==['계약']
    assert {d['source_id'] for d in report['sources'] if d['kind']!='financial'}=={'D1','N1','N3'}
    assert report['events'][0]['source_ids']==['D1','N1','N3']
    assert report['claim_support']
    md=client.get(f'/reports/{data["run_id"]}/download/md').text
    assert '잠정 사건 묶음' in md and '주장별 연결 근거 구절' in md
    again=client.post('/reports',json=payload,headers={'Idempotency-Key':'topic-contract'}).json()
    assert again['run_id']==data['run_id'] and again['reused']
    assert len(list((tmp_path/data['run_id']).glob('*claim_review*.json')))==1


class TopicProvider(SampleProvider):
    def __init__(self,fail=False):
        super().__init__()
        self.searches=[]
        self.fail=fail

    def search_news(self,req,code,query):
        self.searches.append(query)
        if self.fail:
            raise OSError('private-provider-message')
        source=next(d for d in self.documents if d.source_id=='N1').model_copy(deep=True)
        source.source_id='LITIGATION'
        source.url=HttpUrl('https://example.invalid/litigation')
        source.title='데모전자 소송 진행 공지'
        source.content='소송 진행 사실을 공개했다. 사업 영향은 아직 미확인이다.'
        source.event_id='litigation'
        return [source]


def test_one_conditional_topic_lookup_recovers_without_stale_missing(tmp_path):
    provider=TopicProvider()
    report=run(request('데모전자 소송 뉴스를 정리해줘.'),tmp_path,provider=provider)['report']
    assert provider.searches==['소송']
    assert report.retrieval.rounds==2
    assert report.retrieval.status=='covered' and not report.retrieval.unanswered_topics
    assert report.retrieval.additional_news_queries==['소송']
    assert {'LITIGATION'}=={d.source_id for d in report.sources if not d.financial}
    assert not any('판단 보류' in x or '전년 동기 비교 자료 부족' in x for x in report.uncertainties)


def test_missing_topic_skips_paid_model_and_preserves_reason(tmp_path):
    class NeverPaid:
        paid=True
        def write(self,*args):pytest.fail('자료 없으면 유료/모의 모델도 호출 금지')
    provider=TopicProvider(fail=True)
    report_result=run(request('데모전자 소송 뉴스를 정리해줘.'),tmp_path,provider=provider,
                      model=RecordedPaidModel(NeverPaid(),tmp_path))
    report=report_result['report']
    assert provider.searches==['소송']
    assert report.retrieval.status=='abstained' and report.retrieval.rounds==2
    assert report.execution.llm_calls==report.execution.paid_llm_calls==0
    assert not report.issues and not report.risks and not (tmp_path/'paid.json').exists()
    assert report.summary and len(report.financials)==2
    assert any('판단 보류' in x for x in report.uncertainties)
    assert not any('private-provider-message' in x for x in report.uncertainties)
    audit=json.loads(Path(report_result['review_path']).read_text(encoding='utf-8'))
    assert audit['model_skipped_for_missing_topic']


def test_partial_topic_claim_removed_with_audit_before_and_after(tmp_path):
    class Partial:
        def write(self,*args):
            return Draft(issues=[Claim(text='신규 계약 체결 소식',kind='fact',source_ids=['N1']),
                                 Claim(text='소송 진행은 위험하다.',kind='interpretation',source_ids=['N1'])])
    result=run(request('데모전자 계약과 소송 뉴스를 정리해줘.'),tmp_path,model=Partial())
    assert result['report'].retrieval.status=='partial'
    assert len(result['report'].issues)==1
    audit=json.loads(Path(result['review_path']).read_text(encoding='utf-8'))
    assert len(audit['draft_before_numeric_filter']['issues'])==2
    assert len(audit['draft_after_topic_filter']['issues'])==1
    assert audit['topic_filter_decisions'][0]['reason']=='requested_topic_evidence_missing'


@pytest.mark.parametrize('rounds',[1,2,3])
def test_round_cap_and_no_identical_remote_retry(tmp_path,rounds):
    provider=TopicProvider(fail=True)
    report=run(request('데모전자 소송과 배당 뉴스를 정리해줘.'),tmp_path,provider=provider,
               limits=Limits(retrieval_rounds=rounds))['report']
    assert report.retrieval.rounds<=rounds
    assert len(provider.searches)==len(set(provider.searches))==rounds-1
    assert report.retrieval.status=='abstained'


def test_size_limit_does_not_trigger_remote_refetch_of_present_topic(tmp_path):
    provider=TopicProvider()
    report=run(request(),tmp_path,provider=provider,limits=Limits(evidence_chars=1))['report']
    assert report.sources==[] and provider.searches==[]
    assert report.retrieval.rounds==2 and report.retrieval.status=='abstained'
    assert any(x['reason']=='not_selected_within_search_or_size_limit' for x in report.retrieval.excluded)


def test_search_provider_cannot_inject_other_company_future_or_old_docs(tmp_path):
    class Unfiltered(SampleProvider):
        def fetch(self,kind,req,code,target='latest'):
            return [d for d in self.documents if d.kind==kind]
    class BadSearch:
        def search(self,*args):return SampleProvider().documents
    report=run(request(),tmp_path,provider=Unfiltered(),search=BadSearch())['report']
    assert not {'FUTURE','OLD'} & {d.source_id for d in report.sources}
    assert all(d.company_code==report.company_code for d in report.sources)
    old=next(d for d in SampleProvider().documents if d.source_id=='OLD')
    assert LocalSearch().search([old],'소식',request(),'900001',100000)==[]


def test_title_only_evidence_does_not_enable_topic_judgment(tmp_path):
    provider=SampleProvider()
    for source in provider.documents:
        if not source.financial:
            source.coverage='title'
            source.content=source.title
    report=run(request(),tmp_path,provider=provider)['report']
    assert report.retrieval.unanswered_topics==['계약']
    assert report.retrieval.status=='abstained' and report.execution.llm_calls==0


@pytest.mark.parametrize('coverage',['body','summary'])
def test_topic_in_title_without_content_support_skips_model(tmp_path,coverage):
    provider=SampleProvider()
    for source in provider.documents:
        if not source.financial:
            source.coverage=coverage
            source.content='회사가 정기 주주총회 개최 일정을 발표했다.'
    class NeverPaid:
        paid=True
        def write(self,*args):pytest.fail('제목만 관련 있으면 유료 모델 호출 금지')
    report=run(request(),tmp_path,provider=provider,model=NeverPaid())['report']
    assert report.retrieval.unanswered_topics==['계약']
    assert report.retrieval.status=='abstained'
    assert report.execution.llm_calls==report.execution.paid_llm_calls==0


def test_event_groups_keep_sources_and_do_not_merge_different_dates_or_companies():
    source=next(d for d in SampleProvider().documents if d.source_id=='N1')
    same=source.model_copy(deep=True)
    same.source_id='SAME'
    same.event_id='other-provider-id'
    far=same.model_copy(deep=True)
    far.source_id='FAR'
    far.event_id='far-id'
    far.event_date=source.event_date+timedelta(days=5)
    other=same.model_copy(deep=True)
    other.source_id='OTHER'
    other.company_code='000000'
    groups=group_events([source,same,far,other])
    assert len(groups)==3
    pair=next(g for g in groups if len(g.source_ids)==2)
    assert pair.source_ids==['N1','SAME'] and pair.provisional
    assert pair.grouping_basis=='similar_title_and_date'


def test_every_excerpt_is_exact_and_tampering_rejected(tmp_path):
    report=run(request(),tmp_path)['report']
    assert report.claim_support
    by_id={d.source_id:d for d in report.sources}
    for support in report.claim_support:
        for span in support.excerpts:
            assert getattr(by_id[span.source_id],span.field)[span.start:span.end]==span.text
            assert len(span.text)<=280
    edited=report.model_dump(mode='json')
    support=next(x for x in edited['claim_support'] if x['excerpts'])
    support['excerpts'][0]['text']='바꾼 원문'
    with pytest.raises(ValidationError,match='원문과 다름'):
        Report.model_validate(edited)
    source=next(d for d in SampleProvider().documents if d.source_id=='N1')
    assert locate_excerpt(Claim(text='zzzzuniqueword',kind='fact',source_ids=['N1']),source) is None


def test_research_calls_still_obey_tool_budget(tmp_path):
    with pytest.raises(LimitExceeded,match='도구'):
        run(request('데모전자 소송 뉴스를 정리해줘.'),tmp_path,provider=TopicProvider(),limits=Limits(tool_calls=5))
    assert not list(tmp_path.glob('*claim_review*'))


def test_live_news_query_uses_company_and_existing_limits():
    from app.news import NaverNews
    from app.live_provider import LiveProvider
    from app.settings import DataLimits
    class Http:
        def __init__(self):self.requests=[]
        def json(self,url,params,headers):
            self.requests.append((url,params))
            return {'items':[{'title':'데모전자 소송 소식','description':'소송 진행 미확인',
                              'pubDate':'Fri, 02 Oct 2026 09:00:00 +0900',
                              'originallink':'https://example.invalid/news','link':'https://example.invalid/news'}]}
    http=Http()
    provider=LiveProvider.__new__(LiveProvider)
    provider.company={'name':'데모전자','code':'900001'}
    provider.news=NaverNews('fake-id','fake-secret',http,DataLimits(pages=1,news=1))
    docs=provider.search_news(request(),'900001','소송')
    assert len(docs)==1 and docs[0].coverage=='summary'
    assert len(http.requests)==1 and http.requests[0][1]['query']=='데모전자 소송'


def test_bedrock_context_payload_without_real_model_or_network(monkeypatch):
    import app.models as module
    from app.financials import compare
    class Structured:
        def invoke(self,messages):
            self.messages=messages
            return {'parsed':module.BedrockDraft(summary=[],issues=[],positives=[],risks=[],watch_items=[]),'raw':None}
    structured=Structured()
    monkeypatch.setattr(module,'bedrock_structured_model',lambda:structured)
    monkeypatch.setattr(socket.socket,'connect',lambda *args:pytest.fail('실제 Bedrock 호출 금지'))
    model=module.BedrockModel(focus=['issues'])
    context={'topics':['계약'],'unanswered_topics':['소송'],'excluded_topics':['원가']}
    model.set_research_context(context)
    docs=[d for d in SampleProvider().documents if d.source_id in ('N1','N3','D1')]
    model.write(docs,compare(docs))
    payload=json.loads(structured.messages[1].content.split('\n',1)[1])
    assert payload['retrieval_context']==context
    assert payload['provisional_event_groups'][0]['source_ids']==['D1','N1','N3']
    assert '독립 출처의 교차 검증' in structured.messages[0].content


def test_financial_rows_preserved_even_when_backend_ranks_only_news(tmp_path):
    class Complete(SampleProvider):
        def __init__(self):
            super().__init__()
            self.financial_targets=[]
        def fetch(self,kind,req,code,target='latest'):
            if kind=='financial':self.financial_targets.append(target)
            docs=super().fetch(kind,req,code,target)
            if kind=='financial' and target=='latest':
                docs+=super().fetch(kind,req,code,'previous_year')
            return docs
    class OnlyNews:
        def search(self,docs,*args):return [d for d in docs if not d.financial]
    report=run(request(),tmp_path,provider=Complete(),search=OnlyNews())['report']
    assert len([d for d in report.sources if d.financial])==4
    assert next(c for c in report.financials if c.metric=='매출액').yoy_percent==20
    provider=Complete()
    current=provider.fetch('financial',request(),'900001')
    cap=sum(len(d.model_dump_json()) for d in current if d.financial.year==2026)
    provider.financial_targets=[]
    limited=run(request('데모전자 실적만 정리해줘.'),tmp_path/'limited',provider=provider,
                limits=Limits(evidence_chars=cap))['report']
    assert provider.financial_targets==['latest']
    assert limited.retrieval.status=='partial'
    assert any('근거 길이' in x for x in limited.uncertainties)
