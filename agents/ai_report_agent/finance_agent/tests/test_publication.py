import json
from fastapi.testclient import TestClient
from app.graph import run
from app.schemas import Request, Report
from app.models import TemplateModel
from app.harness import Limits
from app.publication import customer_report, customer_markdown
from app.service import create_app
from test_editorial import Editor


def sample(tmp_path, editor=False):
    return run(Request(company='900001',as_of='2026-10-06'),tmp_path,
               model=Editor() if editor else TemplateModel(),mode='live',limits=Limits(llm_calls=4))['report']


def test_unapproved_narrative_is_never_customer_content(tmp_path):
    raw=sample(tmp_path).model_dump(mode='json')
    raw['summary'][0]['text']='UNREVIEWED_SECRET_DRAFT'
    delivery=customer_report(Report.model_validate(raw))
    assert delivery['publication']['kind']=='financial_summary'
    assert delivery['report']['issues']==delivery['report']['positives']==delivery['report']['risks']==[]
    body=json.dumps(delivery,ensure_ascii=False)
    assert 'UNREVIEWED_SECRET_DRAFT' not in body
    assert 'editorial' not in body and 'trace' not in body and 'tokens' not in body
    md=customer_markdown(delivery)
    assert '공시 기반 실적 요약' in md and '편집 품질' not in md


def test_only_approved_review_and_exact_quotes_allow_analysis(tmp_path):
    report=sample(tmp_path,editor=True)
    assert report.editorial['status']=='approved'
    delivery=customer_report(report)
    assert delivery['publication']['kind']=='analysis'
    assert delivery['report']['positives']
    changed=report.model_dump(mode='json')
    changed['positives'][0]['reasoning']['evidence_quote']='원문에 존재하지 않는 다른 인용문입니다.'
    delivery=customer_report(Report.model_validate(changed))
    assert delivery['publication']['kind']=='analysis'
    assert not delivery['report']['positives'] and delivery['report']['risks']


def test_no_verified_financials_withholds_incomplete_report(tmp_path):
    raw=sample(tmp_path).model_dump(mode='json');raw.update(financials=[],indicators=[],claim_support=[])
    delivery=customer_report(Report.model_validate(raw))
    assert delivery['report'] is None and delivery['publication']['status']=='withheld'


def test_customer_read_and_download_apply_same_gate(tmp_path):
    root=tmp_path/'service';directory=root/('a'*32);directory.mkdir(parents=True)
    report=sample(tmp_path/'report')
    (directory/'report.json').write_text(report.model_dump_json(),encoding='utf-8')
    (directory/'execution.json').write_text(json.dumps({'status':'succeeded','tokens':{'input_tokens':999}}),encoding='utf-8')
    client=TestClient(create_app(root))
    data=client.get('/customer/reports/'+'a'*32).json()
    assert data['publication']['kind']=='financial_summary' and 'execution' not in data
    saved=client.get('/customer/reports/'+'a'*32+'/download/json').json()
    assert saved['report']==data['report'] and saved['publication']==data['publication']
    md=client.get('/customer/reports/'+'a'*32+'/download/md')
    assert md.status_code==200 and '공시 기반 실적 요약' in md.text
    raw=report.model_dump(mode='json');raw.update(financials=[],indicators=[],claim_support=[])
    (directory/'report.json').write_text(json.dumps(raw),encoding='utf-8')
    assert client.get('/customer/reports/'+'a'*32+'/download/md').status_code==409


def test_customer_create_and_idempotent_reuse_are_projected(tmp_path):
    def runner(request,directory): return run(request,directory,model=TemplateModel())
    client=TestClient(create_app(tmp_path,runner))
    payload={'company':'900001','as_of':'2026-10-06'}
    headers={'Idempotency-Key':'customer-test-01'}
    first=client.post('/customer/reports',json=payload,headers=headers)
    again=client.post('/customer/reports',json=payload,headers=headers)
    assert first.status_code==again.status_code==201
    assert first.json()['run_id']==again.json()['run_id'] and again.json()['reused']
    assert 'editorial' not in first.json()['report'] and '가상' in first.json()['publication']['title']


def test_writer_preserves_selected_quote_instead_of_lexical_replacement(monkeypatch):
    from app.models import BedrockModel, BedrockDraft
    from app.providers import SampleProvider
    from app.editorial import quote_library
    document=next(d for d in SampleProvider().documents if d.kind=='disclosure')
    document=document.model_copy(update={'content':'선택한 인용 원문을 유지해야 합니다. 다른 대체 구절에는 계약 공급 물량 단어가 있습니다.'})
    quotes=quote_library([document]);ref=next(iter(quotes))
    parsed=BedrockDraft.model_validate(dict(summary=[],issues=[],risks=[],watch_items=[],positives=[
        dict(title='공급 경로',basis='계약 공급 물량 단어에 관한 확인된 근거',impact='물량에 따라 매출 영향이 가능하다.',
             counterpoint='실제 매출 반영 여부는 미확인이다.',condition='납품 공시를 확인한다.',
             evidence_ref=ref,source_ids=[document.source_id])]))
    class Endpoint:
        def invoke(self,messages): return {'parsed':parsed,'raw':None}
    monkeypatch.setattr('app.models.bedrock_structured_model',lambda:Endpoint())
    result=BedrockModel().write([document],[])
    assert result.positives[0].reasoning.evidence_quote==quotes[ref]['text']


def test_partial_review_keeps_supported_sections_and_omits_only_unapproved(tmp_path):
    raw=sample(tmp_path,editor=True).model_dump(mode='json')
    raw['editorial']['status']='needs_revision'
    last=raw['editorial']['history'][-1]
    last['status']='needs_revision'
    last['claims'].append(dict(section='positives',index=1,verdict='revise',problem='미지원 주장',instruction='수정'))
    delivery=customer_report(Report.model_validate(raw))
    assert delivery['publication']['kind']=='analysis'
    assert delivery['report']['positives'] and delivery['report']['risks']
    assert delivery['publication']['status']=='limited'
    assert '사업 전망 분석은 제공을 보류했습니다' not in json.dumps(delivery,ensure_ascii=False)
    assert '긍정 요인' in customer_markdown(delivery)
    assert '위험 요인' in customer_markdown(delivery)
