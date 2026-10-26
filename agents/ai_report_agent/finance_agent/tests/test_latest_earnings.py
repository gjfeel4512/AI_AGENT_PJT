"""새 잠정 발표와 오래된 정기 재무계정이 함께 있는 회귀 사례."""
import json
from datetime import datetime

import pytest

from app.earnings import OfficialEarnings, SAMSUNG_NEWSROOM
from app.graph import run
from app.http_client import ProviderError
from app.live_provider import LiveProvider
from app.models import TemplateModel
from app.output import markdown
from app.providers import SampleProvider
from app.request_planner import FocusedModel, ServiceRequest, plan
from app.schemas import KST
from app.settings import DataLimits
from app.dart import DartClient
from app.research import group_events

URL = SAMSUNG_NEWSROOM + 'test-earnings-release'
ARTICLE = {'@type': 'NewsArticle', 'headline': '삼성전자, 2026년 3분기 잠정실적 발표',
           'datePublished': '2026-10-08T08:00:00+09:00',
           'articleBody': '테스트용 합성 원문. 연결 매출 10조원, 영업이익 1조원. 잠정 수치이다.'}


class ReleaseHttp:
    limits = DataLimits()
    calls = 0
    cache_hits = 0
    warnings = []

    def __init__(self, article=None):
        self.article = ARTICLE if article is None else article
        self.requests = []

    def get(self, url, params=None, ttl=None):
        self.requests.append((url, ttl))
        if url == SAMSUNG_NEWSROOM:
            return (f'<a href="{URL}"><p>{ARTICLE["headline"]}</p><p>2026/10/08</p></a>'
                    f'<a href="https://evil.invalid/kr/release">{ARTICLE["headline"]}</a>').encode()
        assert url == URL
        return ('<script type="application/ld+json">'+json.dumps([self.article])+'</script>').encode()


def test_discovers_official_release_fresh_each_request_and_blocks_future():
    transport = ReleaseHttp()
    provider = OfficialEarnings(transport)
    company = {'name': '삼성전자', 'code': '005930'}
    request = ServiceRequest(company='005930', as_of='2026-10-08', mode='live')
    source = provider.fetch(company, request)[0]
    assert source.earnings_status == 'preliminary' and source.coverage == 'body'
    assert source.financial is None and source.published_at.date().isoformat() == '2026-10-08'
    assert provider.fetch(company, request.model_copy(update={'as_of': datetime(2026, 10, 7).date()})) == []
    assert len(transport.requests) == 4 and all(ttl == 0 for _, ttl in transport.requests)
    assert provider.fetch({'name': '다른기업', 'code': '000660'}, request) == []
    assert len(transport.requests) == 4


@pytest.mark.parametrize('update', [{'datePublished': '2026-10-08T08:00:00'},
                                   {'articleBody': ''}, {'datePublished': 'not-a-date'},
                                   {'dateModified': '2026-10-09T08:00:00+09:00'}])
def test_invalid_official_article_does_not_become_numeric_evidence(update):
    provider = OfficialEarnings(ReleaseHttp({**ARTICLE, **update}))
    assert provider.fetch({'name': '삼성전자', 'code': '005930'},
                          ServiceRequest(company='005930', as_of='2026-10-08')) == []
    assert provider.warnings


def test_financial_only_preserves_preliminary_release_and_regular_comparisons(tmp_path):
    # 샘플 재무계정은 Q2로 바꾸고 그 이후 Q3 잠정 발표를 더한다.
    provider = SampleProvider()
    for document in provider.documents:
        if document.financial:
            document.financial.quarter = 2
    release = OfficialEarnings(ReleaseHttp()).fetch({'name': '삼성전자', 'code': '005930'},
                    ServiceRequest(company='005930', as_of='2026-10-08'))[0]
    release.company_code = '900001'
    provider.documents.append(release)
    req = plan(ServiceRequest(company='데모전자', as_of='2026-10-08', prompt='데모전자 잠정실적만 정리해줘.'))
    report = run(req, tmp_path, provider=provider, model=FocusedModel(TemplateModel(), req.focus))['report']
    assert any(d.earnings_status == 'preliminary' for d in report.sources)
    assert report.financials and all(c.quarter == 2 for c in report.financials)
    assert not report.issues
    result = markdown(report)
    assert '최근 실적 발표 · 잠정실적 포함' in result and '잠정실적 · 확정 전' in result
    assert '연결 매출 10조원' in result and '정기보고서 기준 실적' in result
    assert report.execution.paid_llm_calls == 0


def test_live_provider_targets_earnings_news_and_bypasses_http_cache(monkeypatch):
    monkeypatch.setenv('FINANCE_DART_API_KEY', 'fixture')
    monkeypatch.setenv('FINANCE_NAVER_CLIENT_ID', 'fixture')
    monkeypatch.setenv('FINANCE_NAVER_CLIENT_SECRET', 'fixture')
    provider = LiveProvider()
    assert provider.transport.limits.cache_ttl == 0
    provider.company = {'name': '삼성전자', 'code': '005930'}
    queries = []

    class News:
        def fetch(self, company, request, query=None):
            queries.append(query)
            return []
    provider.news = News()
    req = plan(ServiceRequest(company='삼성전자', as_of='2026-10-08', mode='live',
                              prompt='삼성전자 잠정실적 공시를 정리해줘.'))
    provider.fetch('news', req, '005930')
    assert queries == ['실적']


def test_latest_earnings_gets_dart_body_before_other_major_reports():
    class Http:
        def json(self, *args, **kwargs):
            return {'status': '000', 'total_page': 1, 'list': [
                {'rcept_no': '20261008000001', 'rcept_dt': '20261008', 'report_nm': '주요사항보고서'},
                {'rcept_no': '20261008000002', 'rcept_dt': '20261008', 'report_nm': '연결재무제표기준영업(잠정)실적(공정공시)'}]}

        def get(self, *args, **kwargs):
            raise ProviderError('fixture')

    dart = DartClient('fixture', Http(), limits=DataLimits(disclosures=1, bodies=0))
    sources = dart.disclosures({'name': '삼성전자', 'code': '005930', 'corp_code': 'fixture'},
                              ServiceRequest(company='005930', as_of='2026-10-08'))
    assert len(sources) == 1 and sources[0].earnings_status == 'preliminary'


def test_official_release_survives_dart_failure(monkeypatch):
    monkeypatch.setenv('FINANCE_DART_API_KEY', 'fixture')
    provider = LiveProvider(transport=ReleaseHttp())
    provider.company = {'name': '삼성전자', 'code': '005930'}
    def fail(*args):
        raise ProviderError('fixture')
    monkeypatch.setattr(provider.dart, 'disclosures', fail)
    sources = provider.fetch('disclosure', ServiceRequest(company='005930', as_of='2026-10-08'), '005930')
    assert len(sources) == 1 and sources[0].earnings_status == 'preliminary'
    assert any('DART 공시 조회 실패' in warning for warning in provider.warnings)


def test_recurring_dart_earnings_title_does_not_merge_different_quarters():
    source = OfficialEarnings(ReleaseHttp()).fetch({'name': '삼성전자', 'code': '005930'},
                ServiceRequest(company='005930', as_of='2026-10-08'))[0]
    source.event_id = '연결재무제표기준영업잠정실적공정공시'
    previous = source.model_copy(update={'source_id': 'PREVIOUS-QUARTER',
                        'published_at': datetime(2026, 7, 30, tzinfo=KST)})
    assert len(group_events([source, previous])) == 2
