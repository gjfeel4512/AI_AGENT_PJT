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


def test_annual_history_keeps_gaps_units_losses_and_sources(tmp_path):
    from app.publication import financial_history
    from decimal import Decimal
    report = sample(tmp_path)
    base = next(s for s in report.sources if s.financial)
    sources = []
    for year, value, unit, basis in [(2020, '10', '억원', '연결'), (2024, '-100000000', '원', '연결'),
                                     (2023, '0', '백만원', '연결'), (2024, '2', '억원', '별도')]:
        f = base.financial.model_copy(update=dict(metric='영업이익',year=year,quarter=4,period='누적',
                                                  value=Decimal(value),unit=unit,basis=basis))
        sources.append(base.model_copy(update=dict(source_id=f'{basis}-{year}',financial=f)))
    # 분기 금액을 연간 그래프에 섞지 않는다.
    sources.append(base.model_copy(update=dict(source_id='quarter',financial=base.financial.model_copy(update=dict(year=2025,quarter=3)))))
    report = report.model_copy(update=dict(sources=sources))
    rows = financial_history(report)
    connected = [r for r in rows if r['basis']=='연결']
    assert [r['year'] for r in connected] == list(range(report.as_of.year-5, report.as_of.year))
    assert connected[1]['values'] == []
    assert next(r for r in connected if r['year']==2024)['values'][0]['value'] == '-1.00000000'
    assert Decimal(next(r for r in connected if r['year']==2023)['values'][0]['value']) == 0
    assert next(r for r in connected if r['year']==2024)['values'][0]['source_ids'] == ['연결-2024']
    assert all(r['values'] == [] for r in rows if r['year'] == 2025)


def test_history_sources_are_in_customer_projection(tmp_path):
    delivery = customer_report(sample(tmp_path))
    report = delivery['report']
    ids = {s['source_id'] for s in report['sources']}
    assert all(set(v['source_ids']) <= ids for r in report['financial_history'] for v in r['values'])


def test_history_is_preserved_outside_narrative_document_budget(tmp_path):
    from app.providers import SampleProvider
    from decimal import Decimal
    seed = sample(tmp_path/'seed')
    base = next(s for s in seed.sources if s.financial)
    history = []
    for year in range(2021, 2026):
        for metric in ('매출액', '영업이익', '당기순이익'):
            history.append(base.model_copy(update=dict(source_id=f'HISTORY-{year}-{metric}',
                financial=base.financial.model_copy(update=dict(metric=metric,year=year,quarter=4,
                    period='누적',value=Decimal(0))))))
    class Provider(SampleProvider):
        def financial_history_sources(self, code, as_of):
            return history
    report = run(Request(company='900001',as_of='2026-10-16'),tmp_path/'history',provider=Provider(),
                 model=TemplateModel(),limits=Limits(documents=15))['report']
    assert len(report.financial_history_sources) == 15
    delivery = customer_report(report)['report']
    assert sum(len(r['values']) for r in delivery['financial_history']) == 15
    assert {s.source_id for s in history} <= {s['source_id'] for s in delivery['sources']}


def test_limited_analysis_discloses_incomplete_editorial_approval(tmp_path):
    report = sample(tmp_path,editor=True)
    report.editorial['status']='needs_revision'
    delivery=customer_report(report)
    assert delivery['publication']['status']=='limited'
    assert any('전체 편집 승인은 미완료' in text for text in delivery['report']['limitations'])
