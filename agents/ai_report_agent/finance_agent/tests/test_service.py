import json
import sys
import pytest
from fastapi.testclient import TestClient
from app.service import create_app
from app.harness import LimitExceeded

PAYLOAD = {'company': '데모전자', 'as_of': '2026-10-06'}


def test_health_and_isolated_runs(tmp_path, monkeypatch):
    monkeypatch.delenv('FINANCE_ENABLE_PAID_SERVICE', raising=False)
    client = TestClient(create_app(tmp_path))
    assert client.get('/health').json()['paid_execution_enabled'] is False
    first = client.post('/reports', json=PAYLOAD)
    second = client.post('/reports', json=PAYLOAD)
    assert first.status_code == second.status_code == 201
    assert first.json()['run_id'] != second.json()['run_id']
    for response in (first, second):
        directory = tmp_path / response.json()['run_id']
        record = json.loads((directory / 'execution.json').read_text(encoding='utf-8'))
        assert record['status'] == 'succeeded'
        assert record['paid_llm_calls'] == 0
        assert record['elapsed_seconds'] >= 0
        assert record['tool_calls'] == response.json()['report']['execution']['tool_calls']
        assert len(list(directory.glob('*.md'))) == 1


def test_invalid_input_never_executes(tmp_path):
    def forbidden(*args):
        raise AssertionError('must not execute')
    client = TestClient(create_app(tmp_path, forbidden))
    assert client.post('/reports', json={**PAYLOAD, 'news_days': 0}).status_code == 422
    assert client.post('/reports', json={**PAYLOAD, 'model': 'bedrock'}).status_code == 422
    assert not list(tmp_path.iterdir())


def test_failure_is_redacted_and_logged(tmp_path):
    for error, status, code in [(RuntimeError('SECRET'), 500, 'execution_failed'),
                                (LimitExceeded('SECRET'), 429, 'limit_exceeded')]:
        def fail(*args):
            raise error
        response = TestClient(create_app(tmp_path, fail)).post('/reports', json=PAYLOAD)
        assert response.status_code == status
        assert 'SECRET' not in response.text
        record = (tmp_path / response.json()['detail']['run_id'] / 'execution.json').read_text(encoding='utf-8')
        assert 'SECRET' not in record
        assert json.loads(record)['error_code'] == code


def test_real_child_timeout_is_logged(tmp_path, monkeypatch):
    monkeypatch.setenv('FINANCE_MAX_SECONDS', '0.001')
    response = TestClient(create_app(tmp_path)).post('/reports', json=PAYLOAD)
    assert response.status_code == 504
    directory = tmp_path / response.json()['detail']['run_id']
    record = json.loads((directory / 'execution.json').read_text(encoding='utf-8'))
    assert record['error_code'] == 'execution_timeout'
    assert not (directory / 'request.json').exists()


def test_child_budget_failure_keeps_attempt_counts(tmp_path, monkeypatch):
    monkeypatch.setenv('FINANCE_MAX_TOOL_CALLS', '1')
    response = TestClient(create_app(tmp_path)).post('/reports', json=PAYLOAD)
    assert response.status_code == 429
    directory = tmp_path / response.json()['detail']['run_id']
    record = json.loads((directory / 'execution.json').read_text(encoding='utf-8'))
    assert record['tool_calls'] == 1
    assert record['llm_calls'] == 0
    assert record['counts_scope'] == 'last_checkpoint'
    assert 'company' not in (directory / 'progress.json').read_text(encoding='utf-8')


@pytest.mark.parametrize('mode', ['public', 'live'])
def test_free_worker_selects_template(tmp_path, monkeypatch, mode):
    from app import service_worker
    from app.providers import SampleProvider
    from app.models import TemplateModel
    from app.graph import run
    from app import public_provider, live_provider
    monkeypatch.setattr(public_provider, 'PublicProvider', SampleProvider)
    monkeypatch.setattr(live_provider, 'LiveProvider', SampleProvider)
    monkeypatch.setattr(service_worker, 'load_project_env', lambda: None)
    observed = []
    def capture(request, output, **kwargs):
        assert isinstance(kwargs['model'], TemplateModel)
        observed.append(kwargs['mode'])
        return run(request, output, **kwargs)
    monkeypatch.setattr(service_worker, 'run', capture)
    monkeypatch.setattr(sys, 'argv', ['worker', str(tmp_path)])
    (tmp_path / 'request.json').write_text(json.dumps({**PAYLOAD, 'mode': mode}), encoding='utf-8')
    service_worker.main()
    result = json.loads((tmp_path / 'worker.json').read_text(encoding='utf-8'))
    assert observed == [mode]
    assert result['report']['execution']['paid_llm_calls'] == 0
