import json
import socket
from copy import deepcopy
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.graph import run
from app.models import Draft
from app.schemas import Claim, Request
from app.evaluation import numeric_issues, claim_diagnostics
from app.providers import SampleProvider
from app.service import create_app
from steps.validation_evaluate import evaluate, ROOT


def test_gold_validation_and_normal_claim_retention(monkeypatch):
    monkeypatch.setattr(socket.socket,'connect',lambda *args:pytest.fail('평가 네트워크 금지'))
    result = evaluate()
    assert result['numeric_case_count'] == 53
    assert result['valid_claim_count'] == 29 and result['invalid_claim_count'] == 24
    assert result['valid_claim_retention'] == result['invalid_claim_detection'] == 1
    assert result['false_rejection_count'] == result['missed_invalid_count'] == 0
    assert result['planner_passed'] == result['planner_case_count'] == 16
    assert not result['failures']


def test_bad_gold_reference_cannot_silently_pass():
    dataset = json.loads((ROOT/'data/validation_cases.json').read_text(encoding='utf-8'))
    dataset['numeric_cases'][0]['source_ids'] = ['UNKNOWN']
    with pytest.raises(ValueError,match='정답 출처'):
        evaluate(dataset)


def test_gold_evaluation_reports_misses():
    dataset = json.loads((ROOT/'data/validation_cases.json').read_text(encoding='utf-8'))
    dataset['numeric_cases'][0]['accept'] = False
    result = evaluate(dataset)
    assert result['failure_count'] == 1 and result['missed_invalid_count'] == 1


def test_review_preserves_input_reasons_and_accepted_claims(tmp_path):
    class Model:
        calls = 0
        def write(self,*args):
            self.calls += 1
            return Draft(summary=[Claim(text='1200억원의 매출액입니다.',kind='fact',source_ids=['F2026R']),
                                  Claim(text='1200억원의 영업이익입니다.',kind='fact',source_ids=['F2026R'])],
                         risks=[Claim(text='미확인 금액 987654321억원',kind='interpretation',source_ids=['N1'])])
    model = Model()
    result = run(Request(company='데모전자',as_of='2026-10-06'),tmp_path,model=model)
    report = result['report']
    review = json.loads(Path(result['review_path']).read_text(encoding='utf-8'))
    assert model.calls == 1 and report.execution.paid_llm_calls == 0
    assert len(report.summary) == 1 and report.summary[0].text == '1200억원의 매출액입니다.'
    assert report.analysis_status.risks == 'filtered_out'
    assert len(review['draft_before_numeric_filter']['summary']) == 2
    assert review['accepted_count'] == 1 and review['rejected_count'] == 2
    wrong = next(x for x in review['decisions'] if x['text']=='1200억원의 영업이익입니다.')
    assert wrong['reason_codes'] == ['metric_mismatch'] and wrong['source_ids']==['F2026R']
    assert review['evidence'] == [d.model_dump(mode='json') for d in report.sources]
    assert not review['summary_fallback']
    before = Path(result['review_path']).read_bytes()
    another = run(Request(company='데모전자',as_of='2026-10-06'),tmp_path,model=Model())
    assert another['review_path'] != result['review_path']
    assert Path(result['review_path']).read_bytes() == before


def test_fallback_and_invalid_source_reviews_survive(tmp_path):
    class OnlyBad:
        def write(self,*args):
            return Draft(summary=[Claim(text='1200억원의 영업이익입니다.',kind='fact',source_ids=['F2026R'])])
    result = run(Request(company='데모전자',as_of='2026-10-06'),tmp_path,model=OnlyBad())
    review = json.loads(Path(result['review_path']).read_text(encoding='utf-8'))
    assert review['summary_fallback'] and review['fallback_summary']
    assert not review['draft_after_numeric_filter']['summary']
    class Unknown:
        def write(self,*args):
            return Draft(summary=[Claim(text='출처를 찾을 수 없다.',kind='fact',source_ids=['UNKNOWN'])])
    with pytest.raises(ValueError,match='source_id'):
        run(Request(company='데모전자',as_of='2026-10-06'),tmp_path,model=Unknown())
    reviews = [json.loads(p.read_text(encoding='utf-8')) for p in tmp_path.glob('*_claim_review_*.json')]
    invalid = next(x for x in reviews if x['validation_status']=='invalid_source')
    assert invalid['unknown_source_ids']==['UNKNOWN']
    assert invalid['draft_before_numeric_filter']['summary'][0]['source_ids']==['UNKNOWN']


def test_real_worker_review_is_reused_with_request_key(tmp_path):
    client = TestClient(create_app(tmp_path))
    payload = {'company':'데모전자','as_of':'2026-10-06','prompt':'실적과 위험만 정리해줘.'}
    headers = {'Idempotency-Key':'validation-stage-one'}
    response = client.post('/reports',json=payload,headers=headers)
    assert response.status_code == 201
    directory = tmp_path/response.json()['run_id']
    paths = list(directory.glob('*_claim_review_*.json'))
    assert len(paths)==1
    before = paths[0].read_bytes()
    repeated = client.post('/reports',json=payload,headers=headers)
    assert repeated.json()['reused']
    assert paths[0].read_bytes() == before and len(list(directory.glob('*_claim_review_*.json')))==1


def test_conflicting_prompt_never_executes_or_spends(tmp_path):
    def forbidden(*args):
        pytest.fail('모순 요청은 실행하면 안 됨')
    client = TestClient(create_app(tmp_path,forbidden))
    response = client.post('/reports',json={'company':'삼성전자','as_of':'2026-10-07',
                                          'prompt':'실적은 제외하고 실적만 정리해줘.'})
    assert response.status_code==422 and '모순' in response.json()['detail']
    assert not list(tmp_path.iterdir())


def test_news_decrease_and_unrelated_amount_do_not_hide_metric_errors():
    docs = deepcopy(SampleProvider().documents)
    news = next(d for d in docs if d.source_id=='N1')
    news.content = '매출액은 20% 감소했다. 계약 금액은 1200억원이다.'
    valid = Claim(text='매출액은 20% 감소했다.',kind='fact',source_ids=['N1'])
    assert numeric_issues(valid,docs,[])==(set(),[])
    wrong = Claim(text='1200억원의 영업이익입니다.',kind='fact',source_ids=['N1','F2026R'])
    assert claim_diagnostics(wrong,docs,[])['quantity_mismatches'][0]['reason']=='metric_mismatch'


@pytest.mark.parametrize('text,valid',[
    ('2026년 7월 30일 공시가 제출됐다.',True),
    ('2026-07-30 공시가 제출됐다.',True),
    ('2026.7.30 공시가 제출됐다.',True),
    ('2026년 7월 31일 공시가 제출됐다.',False),
    ('2026년 2월 30일 공시가 제출됐다.',False),
    ('2026년 7월 30일 금액은 30억원이다.',False),
])
def test_cited_full_date_is_checked_as_a_date_not_free_numbers(text,valid):
    from datetime import datetime
    from app.schemas import KST
    source=next(d for d in SampleProvider().documents if d.source_id=='N1').model_copy(deep=True)
    source.published_at=datetime(2026,7,30,tzinfo=KST)
    source.event_date=None
    source.title='공시 안내'
    source.content='공시가 제출됐다.'
    claim=Claim(text=text,kind='fact',source_ids=['N1'])
    absent,wrong=numeric_issues(claim,[source],[])
    assert (not absent and not wrong)==valid


def test_dates_from_uncited_sources_do_not_support_claim():
    from datetime import datetime
    from app.schemas import KST
    docs=SampleProvider().documents
    docs[0].published_at=datetime(2030,1,2,tzinfo=KST)
    claim=Claim(text='2030년 1월 2일 발표했다.',kind='fact',source_ids=['N1'])
    cited=[d for d in docs if d.source_id=='N1']
    cited[0].published_at=datetime(2026,7,30,tzinfo=KST)
    assert numeric_issues(claim,docs,[])[1]


@pytest.mark.parametrize('text,valid',[
    ('2026년 2분기 매출액과 영업이익은 각각 1200억원, 90억원이다.',True),
    ('2026년 2분기 영업이익과 매출액은 각각 90억원, 1200억원이다.',True),
    ('2026년 2분기 매출액과 영업이익은 각각 90억원, 1200억원이다.',False),
    ('2026년 2분기 매출액과 영업이익은 각각 1200원, 90억원이다.',False),
    ('2025년 2분기 매출액과 영업이익은 각각 1200억원, 90억원이다.',False),
    ('매출액과 영업이익은 각각 1200억원이다.',False),
])
def test_respectively_metric_order_and_units_are_preserved(text,valid):
    from app.financials import compare
    docs=SampleProvider().documents
    claim=Claim(text=text,kind='fact',source_ids=['F2026R','F2026P'])
    absent,wrong=numeric_issues(claim,docs,compare(docs))
    assert (not absent and not wrong)==valid


@pytest.mark.parametrize('direction,valid',[('증가',True),('감소',False)])
def test_respectively_percent_shared_direction(direction,valid):
    from app.financials import compare
    docs=SampleProvider().documents
    next(d for d in docs if d.source_id=='F2025P').financial.value=45
    claim=Claim(text=f'2026년 2분기 매출액과 영업이익은 전년 동기 대비 각각 20.00%, 100.00% {direction}했다.',
                kind='fact',source_ids=['F2026R','F2025R','F2026P','F2025P'])
    absent,wrong=numeric_issues(claim,docs,compare(docs))
    assert (not absent and not wrong)==valid


def test_transient_progress_lock_does_not_drop_collected_news(tmp_path,monkeypatch):
    from app.service_records import write_json
    replace=Path.replace
    failures=[]
    def locked_once(path,target):
        if Path(target).name=='progress.json' and not failures:
            failures.append(True)
            raise PermissionError('simulated transient file lock')
        return replace(path,target)
    monkeypatch.setattr(Path,'replace',locked_once)
    result=run(Request(company='데모전자',as_of='2026-10-06'),tmp_path,
               observer=lambda counts:write_json(tmp_path/'progress.json',counts))
    assert failures
    assert {'N1','N3'}<={d.source_id for d in result['report'].sources}
    assert not any('조회 실패' in x for x in result['report'].uncertainties)


def test_persistent_storage_permission_error_is_not_hidden(tmp_path,monkeypatch):
    from app.service_records import write_json
    import app.service_records as records
    calls=[]
    def locked(path,target):
        calls.append(True)
        raise PermissionError('persistent lock')
    monkeypatch.setattr(Path,'replace',locked)
    monkeypatch.setattr(records.time,'sleep',lambda seconds:None)
    with pytest.raises(PermissionError):
        write_json(tmp_path/'progress.json',{'tool_calls':1})
    assert len(calls)==5


@pytest.mark.parametrize('text,valid',[
    ('2026년 2분기 매출액은 1200억원으로 전년동기(2025년 2분기) 1000억원 대비 20.00% 증가했다.',True),
    ('2026년 2분기 매출액은 1200억원으로 전년동기(2025년 2분기) 1000억원 대비 20.00% 감소했다.',False),
    ('2025년 2분기 매출액은 1200억원으로 전년동기(2024년 2분기) 1000억원 대비 20.00% 증가했다.',False),
])
def test_explicit_previous_year_does_not_reassign_yoy_to_previous_year(text,valid):
    from app.financials import compare
    docs=SampleProvider().documents
    claim=Claim(text=text,kind='fact',source_ids=['F2026R','F2025R'])
    absent,wrong=numeric_issues(claim,docs,compare(docs))
    assert (not absent and not wrong)==valid


def test_empty_summary_prefers_accepted_model_fact_without_extra_call(tmp_path):
    class Model:
        calls=0
        def write(self,*args):
            self.calls+=1
            return Draft(summary=[Claim(text='매출액 999999억원',kind='fact',source_ids=['F2026R'])],
                         positives=[Claim(text='매출액 1200억원이다.',kind='fact',source_ids=['F2026R'])])
    model=Model()
    result=run(Request(company='데모전자',as_of='2026-10-06'),tmp_path,model=model)
    assert model.calls==1
    assert result['report'].summary==result['report'].positives
    review=json.loads(Path(result['review_path']).read_text(encoding='utf-8'))
    assert review['summary_fallback_origin']=='accepted_model_facts'
