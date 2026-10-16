"""사업 구조가 다른 미지 기업, 자료 부족, 날짜/출처 경계와 실행 연결 검증."""
import json
from pathlib import Path
from app.business_research import build_dossier
from app.schemas import Request
from app.providers import SampleProvider
from app.models import Draft
from app.graph import run


def official(text, **updates):
    doc = next(d for d in SampleProvider().documents if d.source_id == 'D1')
    return doc.model_copy(update={**dict(content=text, coverage='body', provider='opendart', title='반기보고서'), **updates})


REQ = Request(company='데모전자', as_of='2026-10-06')


def test_unknown_battery_company_discovers_business_without_company_mapping():
    doc = official('당사는 전기차 배터리와 ESS 및 소형전지, 전자재료 사업을 영위합니다.')
    dossier = build_dossier([doc], REQ, doc.company_code)
    assert {a['key'] for a in dossier['areas']} == {'ev_battery', 'ess', 'small_battery', 'materials'}
    assert all(a['status'] == 'needs_research' for a in dossier['areas'])
    for area in dossier['areas']:
        for span in area['excerpts']:
            assert doc.content[span['start']:span['end']] == span['text']


def test_news_title_or_other_company_cannot_establish_business():
    doc = official('ESS 수주가 증가했다.')
    for update in ({'kind':'news'}, {'coverage':'title'}, {'provider':'untrusted'},
                   {'company_code':'000000'}, {'published_at':doc.published_at.replace(year=2030)}):
        assert not build_dossier([doc.model_copy(update=update)], REQ, doc.company_code)['areas']


def test_reference_requires_same_sentence_and_not_only_title():
    doc = official('당사는 ESS를 생산합니다. 전기차 출하는 증가했다.')
    dossier = build_dossier([doc], REQ, doc.company_code)
    ess = next(a for a in dossier['areas'] if a['key'] == 'ess')
    assert ess['status'] == 'needs_research'
    found = official('ESS 수주가 증가했으나 공급 일정은 확인이 필요하다.')
    area = build_dossier([found], REQ, found.company_code)['areas'][0]
    assert area['status'] == 'reference_found'  # 답변 완료/계약 매출 인식으로 승격하지 않음


def test_ascii_terms_do_not_match_inside_unrelated_words():
    doc = official('DEVICES, SUCCESS, HTML은 사업 제품이 아니다.')
    assert not build_dossier([doc], REQ, doc.company_code)['areas']


def test_downstream_materials_and_equity_are_not_manufacturing_businesses():
    doc = official('당사는 전자재료 사업부문을 영위합니다.\n반도체 소재는 HBM 수요 증가로 성장합니다.\n'
                   '디스플레이 소재를 생산합니다.\n스마트폰용 소형전지를 판매합니다.\n'
                   '삼성디스플레이 주식을 처분합니다.')
    keys = {a['key'] for a in build_dossier([doc], REQ, doc.company_code)['areas']}
    assert keys == {'materials', 'small_battery'}


def test_unpunctuated_lines_have_exact_excerpts():
    doc = official('사업 개요\n당사는 ESS를 생산\n위험 관리\n유동성을 관리')
    area = build_dossier([doc], REQ, doc.company_code)['areas'][0]
    assert area['excerpts'][0]['text'] == '당사는 ESS를 생산'


def test_share_disposal_target_profile_cannot_establish_own_business():
    doc = official('처분 대상 회사\n디스플레이생산, 판매', title='주요사항보고서(타법인주식처분)')
    assert not build_dossier([doc], REQ, doc.company_code)['areas']


def test_realistic_segment_share_and_loss_keep_metric_sign_and_current_year():
    from app.numeric_context import contexts, metric_aliases
    text = ('2026년 에너지솔루션 부문 매출액은 전체 매출액의 94%를 차지하며 전년동기 대비 '
            '9,312억원 증가한 6조원이며 영업이익은 8,659억원 증가한 적자 173억원입니다.')
    values = contexts(text, metric_aliases([]))
    share = next(q for q in values if q['quantity'] == '94%')
    loss = next(q for q in values if q['quantity'] == '173억원')
    assert share['metrics'] == ['매출액 비중']
    assert loss['value'] == -173 and loss['metrics'] == ['영업이익'] and loss['year'] == 2026


def test_correct_loss_and_share_pass_but_positive_loss_does_not():
    from app.evaluation import numeric_issues
    from app.schemas import Claim
    doc = official('2026년 에너지솔루션 부문 매출액은 전체 매출액의 94%를 차지하며 전년동기 대비 '
                   '9,312억원 증가한 6조원이며 영업이익은 8,659억원 증가한 적자 173억원입니다.')
    claim = Claim(text='에너지솔루션 부문은 전체 매출의 94%를 차지한다. 영업이익은 -173억원이다.',
                  kind='fact', source_ids=[doc.source_id])
    assert numeric_issues(claim, [doc], []) == (set(), [])
    wrong = claim.model_copy(update={'text':'영업이익은 173억원이다.'})
    assert numeric_issues(wrong, [doc], [])[1]
    contrasting = claim.model_copy(update={'text':'2026년 에너지솔루션 부문 매출은 전년동기 대비 증가했으나 영업이익은 적자(-173억원)를 기록했다.'})
    assert numeric_issues(contrasting, [doc], []) == (set(), [])


def test_graph_researches_gap_once_and_passes_only_selected_sources(tmp_path):
    class Provider(SampleProvider):
        def __init__(self):
            super().__init__()
            self.documents = [official('당사는 ESS를 생산합니다.')]
            self.queries = []
        def search_news(self, request, code, query):
            self.queries.append(query)
            return []
    class Model:
        requires_reasoning = True
        def set_research_context(self, context): self.context = context
        def write(self, *args): return Draft()
    provider, model = Provider(), Model()
    result = run(REQ, tmp_path, provider=provider, model=model)
    assert provider.queries == ['ESS 수주 공급']
    dossier = result['report'].business_research
    assert dossier == model.context['business_research']
    ids = {d.source_id for d in result['report'].sources}
    assert all(set(a['anchor_source_ids']) <= ids for a in dossier['areas'])
    audit = json.loads(Path(result['review_path']).read_text(encoding='utf-8'))
    assert audit['business_research'] == dossier
    assert '사업별 분석 질문' in next(Path(p).read_text(encoding='utf-8') for p in result['paths'] if p.endswith('.md'))


def test_tampered_research_span_is_rejected(tmp_path):
    import pytest
    from pydantic import ValidationError
    from app.schemas import Report
    result = run(REQ, tmp_path)
    doc = result['report'].sources[0]
    report = result['report'].model_dump(mode='json')
    report['business_research'] = {'areas':[{'anchor_source_ids':[doc.source_id],
        'related_source_ids':[], 'excerpts':[{'source_id':doc.source_id,
        'start':0,'end':1,'text':'원문에 없는 내용'}]}]}
    with pytest.raises(ValidationError, match='원문과 다름'):
        Report.model_validate(report)
