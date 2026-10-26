from types import SimpleNamespace
from app.news import NaverNews
from app.settings import DataLimits
from app.providers import SampleProvider
from app.schemas import Request
from app.harness import LimitExceeded


def test_exhausted_news_budget_preserves_summary_without_http(monkeypatch):
    class Transport:
        calls = 20
        limits = DataLimits(http_calls=20)
        def get(self, *args, **kwargs): raise AssertionError('budget exceeded')
        def json(self, *args, **kwargs): raise AssertionError('budget exceeded')
    news = NaverNews('fixture', 'fixture', Transport())
    request = Request(company='900001', as_of='2026-10-06')
    docs = SampleProvider().fetch('news', request, '900001')[:1]
    news.article_links[docs[0].source_id] = 'https://n.news.naver.com/article/001/0000000001'
    monkeypatch.setattr('app.news_body.trusted_article', lambda _: True)
    assert news.enrich(docs, request) == docs
    assert news.fetch({'name':'데모전자','code':'900001'}, request) == []
    assert news.warnings


def test_enrichment_stops_at_last_available_call(monkeypatch):
    class Transport:
        calls = 19
        limits = DataLimits(http_calls=20)
        def get(self, *args, **kwargs):
            assert self.calls < 20
            self.calls += 1
            return b'fixture'
    transport = Transport()
    news = NaverNews('fixture', 'fixture', transport)
    request = Request(company='900001', as_of='2026-10-06')
    base = SampleProvider().fetch('news', request, '900001')[0]
    docs = [base.model_copy(update={'source_id':str(i)}) for i in range(3)]
    for doc in docs: news.article_links[doc.source_id] = 'https://n.news.naver.com/article/001/0000000001'
    monkeypatch.setattr('app.news_body.trusted_article', lambda _: True)
    monkeypatch.setattr('app.news_body.article_excerpt', lambda *_: '')
    assert news.enrich(docs, request) == docs
    assert transport.calls == 20


def test_limit_resource_reaches_api_and_execution_record(tmp_path, monkeypatch):
    import json
    from fastapi.testclient import TestClient
    from app.service import create_app
    def runner(*_): raise LimitExceeded('HTTP 요청 상한 초과')
    client = TestClient(create_app(tmp_path, runner=runner))
    result = client.post('/reports', json={'company':'900001', 'as_of':'2026-10-06'})
    assert result.status_code == 429
    detail = result.json()['detail']
    assert detail['limit_resource'] == 'http'
    record = json.loads((tmp_path/detail['run_id']/'execution.json').read_text(encoding='utf-8'))
    assert record['limit_resource'] == 'http'


def test_customer_failed_retry_preserves_reason_without_reexecution(tmp_path):
    from fastapi.testclient import TestClient
    from app.service import create_app
    calls = []
    def runner(*_):
        calls.append(1)
        raise LimitExceeded('HTTP 요청 상한 초과')
    client = TestClient(create_app(tmp_path, runner=runner))
    payload = {'company':'삼성전자', 'prompt':'삼성전자 리포트 생성',
               'as_of':'2026-10-19', 'mode':'live'}
    headers = {'Idempotency-Key':'failed-report-retry'}
    first = client.post('/customer/reports', json=payload, headers=headers)
    second = client.post('/customer/reports', json=payload, headers=headers)
    assert first.status_code == 429 and second.status_code == 409
    assert second.json()['reused'] is True
    assert second.json()['detail']['error_code'] == 'limit_exceeded'
    assert second.json()['detail']['limit_resource'] == 'http'
    assert len(calls) == 1
