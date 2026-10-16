import json
import sys
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
from app.service import create_app
from app.request_planner import plan, ServiceRequest, FocusedModel
from app.models import MockModel, Draft
from app.paid_execution import RecordedPaidModel
from app.service_records import claim, write_json
from app.graph import run
from app.schemas import Request

PAYLOAD = {'company': '데모전자', 'as_of': '2026-10-06', 'prompt': '데모전자 실적과 위험 요인을 정리해줘.'}


def test_request_focus_and_free_defaults():
    request = plan(ServiceRequest(**PAYLOAD))
    assert request.company == '900001'
    assert request.focus == ['financials', 'risks']
    assert request.writer == 'template'


@pytest.mark.parametrize('prompt', ['삼성전자 분석해줘', '2025-01-01 기준으로 분석해줘',
                                   '목표주가 알려줘', '지난 30일 뉴스', '2025년 2분기 실적', '날씨 알려줘'])
def test_unsupported_or_conflicting_request(prompt):
    with pytest.raises(ValueError):
        plan(ServiceRequest(**{**PAYLOAD, 'prompt': prompt}))


def test_focus_changes_draft_without_changing_financials(tmp_path):
    request = Request(company='900001', as_of='2026-10-06')
    report = run(request, tmp_path, model=FocusedModel(MockModel(), ['risks']))['report']
    assert report.risks
    assert not report.issues and not report.positives
    assert report.financials


def test_home_example_and_downloads(tmp_path):
    client = TestClient(create_app(tmp_path))
    assert '리포트 만들기' in client.get('/').text
    assert client.get('/assets/app.js').status_code == 200
    assert client.get('/assets/unknown').status_code == 404
    example = client.get('/examples/final').json()
    assert example['example'] and example['report']['as_of'] == '2026-10-06'
    response = client.post('/reports', json=PAYLOAD)
    assert response.status_code == 201
    result = response.json()
    assert result['plan']['focus'] == ['financials', 'risks']
    assert not result['report']['issues']
    assert client.get('/reports/'+result['run_id']).json()['report'] == result['report']
    assert client.get('/reports/'+result['run_id']+'/download/json').json() == result['report']
    assert '기업 분석 리포트' in client.get('/reports/'+result['run_id']+'/download/md').text
    assert client.get('/reports/not-a-run/download/json').status_code == 404


def test_retransmission_and_restart_never_execute_twice(tmp_path):
    attempts = []
    def runner(request, directory):
        attempts.append(1)
        return run(Request(company=request.company, as_of=request.as_of), directory)
    client = TestClient(create_app(tmp_path, runner))
    headers = {'Idempotency-Key': 'repeat-request-001'}
    first = client.post('/reports', json=PAYLOAD, headers=headers).json()
    second = TestClient(create_app(tmp_path, runner)).post('/reports', json=PAYLOAD, headers=headers).json()
    assert second['reused'] and second['run_id'] == first['run_id']
    assert len(attempts) == 1
    assert client.post('/reports', json={**PAYLOAD, 'news_days': 8}, headers=headers).status_code == 409


def test_concurrent_claims_only_one_wins(tmp_path):
    def submit(_):
        try:
            return claim(tmp_path, 'concurrent-request', PAYLOAD)
        except ValueError:
            return None
    with ThreadPoolExecutor(max_workers=4) as pool:
        claims = [x for x in pool.map(submit, range(8)) if x]
    assert sum(not reused for _, reused in claims) == 1
    assert len({run_id for run_id, _ in claims}) == 1


def test_paid_disabled_and_key_required(tmp_path, monkeypatch):
    monkeypatch.delenv('FINANCE_ENABLE_PAID_SERVICE', raising=False)
    def forbidden(*args):
        pytest.fail('실행하면 안 됩니다')
    client = TestClient(create_app(tmp_path, forbidden))
    paid = {'company': '삼성전자', 'as_of': '2026-10-06', 'mode': 'live', 'writer': 'bedrock'}
    assert client.post('/reports', json=paid).status_code == 403
    monkeypatch.setenv('FINANCE_ENABLE_PAID_SERVICE', '1')
    assert client.post('/reports', json=paid).status_code == 422
    assert client.post('/reports', json=paid, headers={'Idempotency-Key': 'paid-request-01', 'Origin':'https://example.com'}).status_code == 403


def test_failed_paid_attempt_is_preserved_and_not_retried(tmp_path, monkeypatch):
    monkeypatch.setenv('FINANCE_ENABLE_PAID_SERVICE', '1')
    class Failing:
        tokens = {'input_tokens': 9}
        def write(self, *args):
            raise RuntimeError('SECRET')
    attempts = []
    def runner(request, directory):
        attempts.append(1)
        RecordedPaidModel(Failing(), directory).write([], [])
    client = TestClient(create_app(tmp_path, runner))
    payload = {'company':'삼성전자','as_of':'2026-10-06','mode':'live','writer':'bedrock'}
    headers = {'Idempotency-Key':'failed-paid-request'}
    response = client.post('/reports', json=payload, headers=headers)
    assert response.status_code == 500 and 'SECRET' not in response.text
    run_id = response.json()['detail']['run_id']
    record = client.get('/reports/'+run_id).json()['execution']
    assert record['paid_llm_calls'] == 1 and record['tokens'] == {'input_tokens': 9}
    assert record['paid_status'] == 'failed'
    assert client.post('/reports', json=payload, headers=headers).status_code == 409
    assert len(attempts) == 1


def test_unknown_paid_timeout_preserves_attempt(tmp_path, monkeypatch):
    from app.service_execution import ExecutionTimeout
    monkeypatch.setenv('FINANCE_ENABLE_PAID_SERVICE', '1')
    def timeout(request, directory):
        write_json(directory/'paid.json', {'status':'started','paid_llm_calls':1,'tokens':None})
        raise ExecutionTimeout()
    client = TestClient(create_app(tmp_path, timeout))
    response = client.post('/reports', json={'company':'005930','as_of':'2026-10-06','mode':'live','writer':'bedrock'}, headers={'Idempotency-Key':'unknown-paid-request'})
    assert response.status_code == 504
    record = client.get('/reports/'+response.json()['detail']['run_id']).json()['execution']
    assert record['paid_status'] == 'unknown' and record['paid_llm_calls'] == 1
    assert record['tokens'] is None


def test_paid_wrapper_single_attempt(tmp_path):
    class Fake:
        tokens = {'total_tokens': 10}
        def write(self, *args):
            return Draft()
    model = RecordedPaidModel(Fake(), tmp_path)
    model.write([], [])
    with pytest.raises(RuntimeError):
        model.write([], [])
    assert json.loads((tmp_path/'paid.json').read_text(encoding='utf-8'))['status'] == 'completed'


def test_worker_paid_route_with_fake_model(tmp_path, monkeypatch):
    from app import service_worker, live_provider
    from app.providers import SampleProvider
    class FakePaid(MockModel):
        paid = True
        tokens = {'input_tokens': 3, 'output_tokens': 2, 'total_tokens': 5}
        def __init__(self, focus=()): self.focus = focus
    monkeypatch.setenv('FINANCE_ENABLE_PAID_SERVICE', '1')
    monkeypatch.setattr(service_worker, 'load_project_env', lambda: None)
    monkeypatch.setattr(service_worker, 'BedrockModel', FakePaid)
    monkeypatch.setattr(live_provider, 'LiveProvider', SampleProvider)
    monkeypatch.setattr(sys, 'argv', ['worker', str(tmp_path)])
    write_json(tmp_path/'request.json', {'company':'900001','as_of':'2026-10-06','mode':'live','writer':'bedrock','focus':['risks']})
    service_worker.main()
    report = json.loads((tmp_path/'worker.json').read_text(encoding='utf-8'))['report']
    assert report['execution']['paid_llm_calls'] == 1
    assert report['execution']['tokens']['total_tokens'] == 5
    assert not report['issues'] and report['risks']
