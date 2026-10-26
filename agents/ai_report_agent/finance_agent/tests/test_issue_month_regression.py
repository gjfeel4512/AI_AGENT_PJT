import json
from pathlib import Path
import pytest
from app.evaluation import claim_diagnostics
from app.schemas import Claim, Evidence, Request
from app.graph import run
from app.harness import Limits
from test_editorial import Editor, draft


@pytest.mark.parametrize('text,valid', [
    ('10월 계약 보도',True), ('2026년 10월 계약 보도',True),
    ('11월 계약 보도',False), ('2027년 10월 계약 보도',False),
    ('13월 계약 보도',False), ('매출 10억원',False)])
def test_month_metadata_is_date_evidence_not_money(text,valid):
    from app.providers import SampleProvider
    d=SampleProvider().documents[0].model_copy(update={
        'published_at':__import__('datetime').datetime.fromisoformat('2026-10-08T09:00:00+09:00'),
        'title':'공급계약 발표', 'content':'배터리 소재 공급계약 체결 사실을 발표했다.', 'financial':None})
    result=claim_diagnostics(Claim(text=text,kind='fact',source_ids=[d.source_id]),[d],[])
    assert (not result['unsupported_numbers'] and not result['quantity_mismatches']) == valid


def test_saved_sdi_issue_survives_numeric_validation():
    fixture=Path(__file__).resolve().parent/'fixtures/sdi_issue.json'
    raw=json.loads(fixture.read_text(encoding='utf-8'))
    issue=Claim.model_validate(raw['issue'])
    evidence=[Evidence.model_validate(d) for d in raw['evidence']]
    assert claim_diagnostics(issue,evidence,[]) == {'unsupported_numbers':[], 'quantity_mismatches':[]}


def test_issue_filtered_state_reaches_markdown(tmp_path):
    class InvalidIssue(Editor):
        editorial_enabled=False
        def write(self,*args):
            d=draft()
            d.issues=[Claim(text='13월 공급 계약 발표',kind='fact',source_ids=['D1'])]
            return d
    result=run(Request(company='900001',as_of='2026-10-06'),tmp_path,
               model=InvalidIssue(),limits=Limits(llm_calls=1))
    assert not result['report'].issues
    assert result['report'].analysis_status.issues=='filtered_out'
    markdown=next(tmp_path.glob('*.md')).read_text(encoding='utf-8')
    assert '## 주요 뉴스·공시 이슈\n\n- 검증에서 제외' in markdown
