import json
from pathlib import Path
import pytest
from app.editorial import EditorialReview, ClaimReview, quote_library
from app.models import Draft
from app.graph import run
from app.schemas import Request, Claim
from app.harness import Limits
from app.providers import SampleProvider
from app.paid_execution import RecordedPaidModel
from test_business_reasoning import point


def draft():
    d = next(d for d in SampleProvider().documents if d.source_id == 'D1')
    def analysis():
        c = point()
        c.reasoning.evidence_quote = d.content
        return c
    return Draft(summary=[Claim(text='신규 공급 계약의 실제 납품 여부를 확인해야 한다.',kind='interpretation',source_ids=['D1'])],
                 positives=[analysis()],risks=[analysis()])


def assessment(d, approve=True):
    return EditorialReview(evidence=3,causality=3,business_specificity=3,uncertainty=3,usefulness=3,
        claims=[ClaimReview(section=s,index=i,verdict='supported' if approve or s!='positives' else 'revise',
                           problem='' if approve else '가격 안정성 근거 부족', instruction='공급 안정성과 가격을 구분')
                for s in ('summary','issues','positives','risks') for i,_ in enumerate(getattr(d,s))],
        overall='검토 완료' if approve else '수정 필요')


class Editor:
    editorial_enabled = True
    requires_reasoning = True
    requires_reasoning_quote = True
    def write(self,*args): return draft()
    def review(self,d,e,c,stage='initial'): return assessment(d,stage=='final')
    def revise(self,d,e,c,feedback): return draft()


def test_editorial_loop_revises_once_and_reviews_final(tmp_path):
    r=run(Request(company='900001',as_of='2026-10-06'),tmp_path,model=Editor(),limits=Limits(llm_calls=4))
    report=r['report']
    assert report.execution.llm_calls==4
    assert report.editorial['status']=='approved' and len(report.editorial['history'])==2
    assert report.positives and report.risks
    audit=json.loads(Path(r['review_path']).read_text(encoding='utf-8'))
    assert 'editorial_revision_raw' in audit and 'editorial_revision_numeric' in audit


def test_small_budget_never_silently_approves_or_revises(tmp_path):
    r=run(Request(company='900001',as_of='2026-10-06'),tmp_path,model=Editor(),limits=Limits(llm_calls=2))['report']
    assert r.execution.llm_calls==2 and r.editorial['status']=='needs_revision'
    assert not r.positives and r.risks


def test_missing_or_duplicate_claim_reviews_fail_closed():
    d=draft(); a=assessment(d)
    a.claims.append(a.claims[0])
    assert not a.decision(d)['review_complete']
    a.claims=[]
    assert a.decision(d)['status']=='needs_revision'
    assert assessment(Draft()).decision(Draft())['status']=='needs_revision'


def test_revised_unverified_numbers_are_filtered_before_final_review(tmp_path):
    class BadRevision(Editor):
        def revise(self,*args):
            d=draft(); d.positives[0].reasoning.basis='확인되지 않은 계약 금액은 987654321억원이다.'
            return Draft.model_validate(d.model_dump())
    r=run(Request(company='900001',as_of='2026-10-06'),tmp_path,model=BadRevision(),limits=Limits(llm_calls=4))['report']
    assert not r.positives and r.editorial['status']=='needs_revision'


def test_quote_library_copies_only_exact_source_passages():
    docs=SampleProvider().documents
    library=quote_library(docs)
    assert library
    byid={d.source_id:d for d in docs}
    for ref, q in library.items():
        start=int(ref.rsplit('@',1)[1])
        assert byid[q['source_id']].content[start:start+len(q['text'])]==q['text']


def test_quote_library_excludes_synthetic_headings_and_preserves_later_risks():
    doc = next(d for d in SampleProvider().documents if d.source_id=='D1').model_copy(update={
        'content':'[사업·제품·수요: 원문 발췌]\n'+('제품 설명은 확인한 원문에 있습니다.\n'*35)+
                  '[중간 생략]\n당사는 기능통화 외의 통화로 표시되는 판매, 구매 및 차입에 대해 환위험에 노출되어 있습니다.'})
    quotes=quote_library([doc])
    assert all(not q['text'].lstrip().startswith('[') for q in quotes.values())
    assert any('환위험' in q['text'] for q in quotes.values())


def test_approval_cannot_be_attached_to_unreviewed_claims(tmp_path):
    from app.schemas import Report
    from pydantic import ValidationError
    report=run(Request(company='900001',as_of='2026-10-06'),tmp_path,model=Editor(),limits=Limits(llm_calls=4))['report']
    data=report.model_dump(mode='json')
    data['editorial']['history'][-1]['claims']=[]
    with pytest.raises(ValidationError,match='불일치'):Report.model_validate(data)


def test_sales_delta_after_share_does_not_lose_metric():
    from app.numeric_context import contexts,metric_aliases
    q=contexts('2026년 매출액은 전체 매출액의 94%를 차지하며 전년동기 대비 9,312억원 증가했다.',metric_aliases([]))
    assert q[1]['metrics']==['매출액']
    for text in ('전자재료 부문 매출은 전체의 6%(4,718억원)이다.', '전자재료 부문은 전체 매출의 6%에 불과하다.'):
        assert contexts(text,metric_aliases([]))[0]['metrics']==['매출액 비중']


def test_missing_previous_account_fetches_official_prior_report_once():
    from app.dart import DartClient
    from app.schemas import Financial
    from decimal import Decimal
    source=next(d for d in SampleProvider().documents if d.financial)
    current=source.model_copy(update={'financial':Financial(metric='매출액',value=Decimal('200'),unit='억원',
                basis='연결',year=2026,quarter=2,period='분기')})
    class Http:
        calls=0
        def json(self,url,params):
            self.calls+=1
            assert params['bsns_year']==2025 and params['reprt_code']=='11012' and params['fs_div']=='CFS'
            return {'status':'000','list':[{'account_id':'ifrs-full_Revenue','account_nm':'매출액','sj_div':'IS',
                'currency':'KRW','rcept_no':'20250814003107','thstrm_amount':'10000000000'}]}
    http=Http(); client=DartClient('fixture',http)
    req=Request(company='900001',as_of='2026-10-06'); key=('900001',req.as_of)
    client.financial_cache[key]=[current];client.financial_year[key]=2026
    prior=client.financials({'code':'900001','corp_code':'fixture'},req,'previous_year')
    assert len(prior)==1 and prior[0].financial.value==100 and prior[0].financial.year==2025
    assert client.financials({'code':'900001','corp_code':'fixture'},req,'previous_year')==prior
    assert http.calls==1


def test_paid_review_failure_preserves_real_attempt_count_and_prevents_retry(tmp_path):
    class Failing(Editor):
        tokens=None
        editorial_diagnostic={'stage':'initial','error_class':'MissingParsedResponse','content':[],
                              'tool_calls':[],'invalid_tool_calls':[],'stop_reason':'end_turn'}
        def review(self,*args,**kwargs): raise RuntimeError('failure')
    model=RecordedPaidModel(Failing(),tmp_path)
    model.write([],[])
    with pytest.raises(RuntimeError):model.review(draft(),[],[])
    assert json.loads((tmp_path/'paid.json').read_text())['paid_llm_calls']==2
    assert json.loads((tmp_path/'diagnostic_review_initial.json').read_text())['error_class']=='MissingParsedResponse'
    with pytest.raises(RuntimeError):model.review(draft(),[],[])
    assert json.loads((tmp_path/'paid.json').read_text())['paid_llm_calls']==2


def test_unchanged_supported_claims_survive_partial_final_review():
    from app.editorial import retain_unchanged_reviews
    previous=draft()
    initial=assessment(previous)
    partial=EditorialReview(evidence=3,causality=3,business_specificity=3,uncertainty=3,usefulness=3,claims=[],overall='일부 검토')
    restored=retain_unchanged_reviews(previous,initial,previous,partial)
    assert len(restored.claims)==len(initial.claims)
    changed=Draft.model_validate(previous.model_dump())
    changed.positives[0].heading='변경된 주장'
    restored=retain_unchanged_reviews(previous,initial,changed,partial)
    assert ('positives',0) not in {(c.section,c.index) for c in restored.claims}
    explicit=partial.model_copy(update={'claims':[ClaimReview(section='risks',index=0,verdict='remove',problem='제외',instruction='삭제')]})
    restored=retain_unchanged_reviews(previous,initial,previous,explicit)
    assert next(c for c in restored.claims if c.section=='risks').verdict=='remove'


def test_partial_final_review_keeps_only_explicit_or_unchanged_supported(tmp_path):
    class PartialEditor(Editor):
        def review(self,d,e,c,stage='initial'):
            if stage=='initial':return assessment(d,False)
            return EditorialReview(evidence=3,causality=3,business_specificity=3,uncertainty=3,usefulness=3,
                claims=[ClaimReview(section='positives',index=0,verdict='revise',problem='보완 필요',instruction='수정')],overall='부분 검토')
    report=run(Request(company='900001',as_of='2026-10-06'),tmp_path,model=PartialEditor(),limits=Limits(llm_calls=4))['report']
    assert report.risks and report.summary and not report.positives
    assert report.editorial['status']=='needs_revision'
