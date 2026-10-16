"""재현된 앱 오류를 무료 데이터만으로 회귀 검사한다."""
import pytest
from app.request_planner import plan, ServiceRequest, FocusedModel
from app.schemas import Request, Claim, Report
from app.providers import SampleProvider
from app.graph import run
from app.models import MockModel, Draft
from app.output import markdown
from app.evaluation import numeric_issues, remove_unsupported_numbers, report_checks
from app.financials import compare


@pytest.mark.parametrize('prompt,expected', [
    ('위험 요인은 빼고 실적만 정리해줘.', ['financials']),
    ('리스크 제외하고 실적 정리해줘.', ['financials']),
    ('뉴스 말고 위험만 분석해줘.', ['risks']),
    ('긍정 없이 실적과 위험 요인을 정리해줘.', ['financials', 'risks']),
    ('실적만 정리해줘.', ['financials']),
])
def test_negation_and_only(prompt, expected):
    assert plan(ServiceRequest(company='삼성전자', as_of='2026-10-07', prompt=prompt)).focus == expected


@pytest.mark.parametrize('prompt', ['LG전자 실적을 정리해줘.', '삼성전자 실적과 LG전자 뉴스를 정리해줘.', '어제 기준 삼성전자 실적을 정리해줘.',
                                   '오늘 실적 정리해줘.', '지난주 뉴스 정리해줘.'])
def test_unknown_company_and_relative_dates_rejected(prompt):
    with pytest.raises(ValueError):
        plan(ServiceRequest(company='삼성전자', as_of='2026-10-07', prompt=prompt))


def test_checked_focus_cannot_silently_override_exclusion():
    with pytest.raises(ValueError, match='충돌'):
        plan(ServiceRequest(company='삼성전자', as_of='2026-10-07', focus=['risks'], prompt='위험 빼고 실적만'))


def test_unselected_sections_preserved_in_all_downloads(tmp_path):
    report = run(Request(company='데모전자', as_of='2026-10-06'), tmp_path,
                 model=FocusedModel(MockModel(), ['financials']))['report']
    assert report.analysis_status.positives == report.analysis_status.risks == 'not_requested'
    assert report.requested_sections == ['financials']
    assert markdown(report).count('이번 요청에서 선택하지 않은 항목') == 3
    assert Report.model_validate_json(report.model_dump_json()) == report
    legacy = report.model_dump(mode='json')
    legacy.pop('requested_sections')
    assert Report.model_validate(legacy).requested_sections is None


@pytest.mark.parametrize('text', ['매출액 1200%입니다.', '매출액 1200원입니다.',
                                 '영업이익 1200억원입니다.', '2025년 매출액 1200억원입니다.',
                                 '2026년 1분기 매출액 1200억원입니다.', '별도 매출액 1200억원입니다.',
                                 '누적 매출액 1200억원입니다.', '영업이익 1200억원과 매출 90억원입니다.'])
def test_wrong_units_metric_or_period_filtered(text):
    docs = SampleProvider().documents
    current = next(d for d in docs if d.source_id == 'F2026R')
    claim = Claim(text=text, kind='fact', source_ids=[current.source_id])
    assert numeric_issues(claim, docs, compare(docs))[1]
    draft, removed = remove_unsupported_numbers(Draft(summary=[claim]), docs, compare(docs))
    assert not draft.summary and removed == 1


def test_negative_sign_and_metadata_not_treated_as_evidence():
    current = next(d for d in SampleProvider().documents if d.source_id == 'F2026R').model_copy(deep=True)
    current.financial.value = -1200
    claim = Claim(text='매출액 1200억원', kind='fact', source_ids=[current.source_id])
    assert numeric_issues(claim, [current], [])[1]
    claim.text = '기업의 금액 900001억원'
    assert numeric_issues(claim, [current], [])[0]
    claim.text = '매출액 -1200억원'
    assert numeric_issues(claim, [current], []) == (set(), [])


def test_supported_financial_claims_remain(tmp_path):
    report = run(Request(company='데모전자', as_of='2026-10-06'), tmp_path)['report']
    assert len(report.summary) == 2
    checks = report_checks(report)
    assert not checks['numbers_not_found_in_cited_evidence'] and not checks['quantity_mismatches']
    claim = report.summary[0]
    claim.text = '매출액 1200%'
    claim.source_ids = ['F2026R']
    assert report_checks(report)['quantity_mismatches']


def test_valid_previous_year_clause_kept():
    docs = SampleProvider().documents
    claim = Claim(text='2026년 2분기 매출액 1200억원, 전년 동기 매출액 1000억원',
                  kind='fact', source_ids=['F2026R','F2025R'])
    assert numeric_issues(claim, docs, compare(docs)) == (set(), [])


def test_empty_ai_summary_uses_python_financials_without_extra_call(tmp_path):
    class EmptySummary:
        calls = 0
        def write(self, *args):
            self.calls += 1
            return Draft()
    model = EmptySummary()
    report = run(Request(company='데모전자', as_of='2026-10-06'), tmp_path, model=model)['report']
    assert model.calls == 1 and len(report.summary) == 2
    assert not report_checks(report)['quantity_mismatches']
