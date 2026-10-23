import importlib.util
import json
from copy import deepcopy
from datetime import date
from pathlib import Path
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from app.supervisor_input import SupervisorReportInput

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location('report_input_builder', ROOT/'sample/invest_agent_new/report_input.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def payload():
    task = SimpleNamespace(id='r1', service='report', question='삼성전자 리포트 생성', depends_on=[])
    return builder.build_report_input(task, request_id='request-0001', company_code='005930',
                                     as_of=date(2026,10,22), dependency_results={})


def financial():
    return dict(task_id='f1', service='financial', status='ok', financials=[dict(
        company_code='005930', financial=dict(metric='매출액', value='0', unit='원',
            basis='연결', year=2025, quarter=4, period='누적'),
        source=dict(source_id='DART-1', url='https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260315000001',
                    provider='team-db', published_at='2026-03-15T00:00:00+09:00'))])


def test_default_input_does_no_paid_or_db_work():
    value = SupervisorReportInput.model_validate(payload())
    assert value.writer == 'template' and value.persist_financials is False
    assert value.mode == 'live' and value.upstream == []
    assert value.company == '005930'


def test_dependency_values_and_sources_preserved_without_mutation():
    item = financial()
    deps = {'f1': {'report_input': item}, 'unrelated': {'answer':'ignored'}}
    task = SimpleNamespace(id='r1', service='report', question='실적 리포트', depends_on=['f1'])
    data = builder.build_report_input(task, request_id='request-0001', company_code='005930',
                                    as_of=date(2026,10,22), dependency_results=deps)
    value = SupervisorReportInput.model_validate_json(json.dumps(data, ensure_ascii=False))
    assert value.upstream[0].financials[0].financial.value == 0
    assert len(value.upstream) == 1
    data['upstream'][0]['status'] = 'failed'
    assert item['status'] == 'ok'


@pytest.mark.parametrize('change', [
    {'company':'삼성전자'}, {'persist_financials':True}, {'schema_version':'2'},
    {'writer':'unknown'}, {'focus':['risks','risks']}, {'news_days':366},
    {'prompt':' '}, {'unexpected':'field'},
])
def test_rejects_invalid_request(change):
    data = payload(); data.update(change)
    with pytest.raises(ValidationError): SupervisorReportInput.model_validate(data)


@pytest.mark.parametrize('case', ['company','future','timezone','nan','failed','duplicate','source_conflict'])
def test_rejects_unusable_upstream(case):
    data=payload(); item=financial(); data['upstream']=[item]
    row=item['financials'][0]
    if case=='company': row['company_code']='000660'
    if case=='future': row['source']['published_at']='2027-01-01T00:00:00+09:00'
    if case=='timezone': row['source']['published_at']='2026-03-15T00:00:00'
    if case=='nan': row['financial']['value']='NaN'
    if case=='failed': item['status']='failed'
    if case in ('duplicate','source_conflict'):
        other=deepcopy(row); item['financials'].append(other)
        if case=='source_conflict':
            other['financial']['metric']='영업이익'; other['source']['provider']='opendart'
    with pytest.raises(ValidationError): SupervisorReportInput.model_validate(data)


def test_builder_rejects_unstructured_financial_answer():
    task=SimpleNamespace(id='r1',service='report',question='리포트',depends_on=['f1'])
    with pytest.raises(ValueError, match='구조화'):
        builder.build_report_input(task,request_id='request-0001',company_code='005930',
            as_of=date(2026,10,22),dependency_results={'f1':{'answer':'매출 100억원'}})


def test_published_json_schema_is_current():
    saved=json.loads((ROOT/'contracts/report-input-v1.schema.json').read_text(encoding='utf-8'))
    assert saved == SupervisorReportInput.model_json_schema()


def test_validation_endpoint_never_executes_report(tmp_path):
    from fastapi.testclient import TestClient
    from app.service import create_app
    def forbidden(*args, **kwargs):
        raise AssertionError('validation must not generate a report')
    client=TestClient(create_app(tmp_path,runner=forbidden))
    response=client.post('/integration/report-input/validate',json=payload())
    assert response.status_code == 200
    assert response.json()['persist_financials'] is False
    assert not list(tmp_path.iterdir())
    invalid=payload(); invalid['persist_financials']=True
    assert client.post('/integration/report-input/validate',json=invalid).status_code == 422


@pytest.mark.parametrize('case', ['ok','future','timezone','nan'])
def test_market_values_follow_same_company_and_time_rules(case):
    data=payload()
    source=dict(source_id='KIS-quote', url='https://openapi.koreainvestment.com/',
                provider='kis', published_at='2026-10-22T14:00:00+09:00')
    row=dict(company_code='005930',metric='현재가',value='70000',unit='원',
             observed_at='2026-10-22T14:00:00+09:00',source=source)
    if case=='future': row['observed_at']='2026-10-23T00:00:00+09:00'
    if case=='timezone': row['observed_at']='2026-10-22T14:00:00'
    if case=='nan': row['value']='Infinity'
    data['upstream']=[dict(task_id='a1',service='api',status='ok',market_values=[row])]
    if case=='ok':
        assert SupervisorReportInput.model_validate(data).upstream[0].market_values[0].unit=='원'
    else:
        with pytest.raises(ValidationError): SupervisorReportInput.model_validate(data)

def test_supervisor_original_question_controls_actual_report_sections(tmp_path):
    from app.graph import run
    from app.models import MockModel
    from app.request_planner import ServiceRequest, plan
    from app.harness import Limits
    task=SimpleNamespace(id='r1',service='report',
        question='삼성전자 리포트 생성 (시장 데이터 및 재무제표 종합 분석)',depends_on=[])
    data=builder.build_report_input(task,request_id='scope-request-01',company_code='900001',
        as_of=date(2026,10,6),dependency_results={},prompt='데모전자 리포트 생성')
    request=plan(ServiceRequest(company=data['company'],as_of=data['as_of'],prompt=data['prompt']))
    assert request.focus==[]  # Empty means the complete report, not financial-only.
    report=run(request,tmp_path,model=MockModel(),limits=Limits())['report']
    assert report.analysis_status.positives!='not_requested'
    assert report.analysis_status.risks!='not_requested'
    assert report.positives and report.risks


def test_original_explicit_report_restrictions_still_apply():
    from app.request_planner import ServiceRequest, plan
    def selected(prompt):
        return plan(ServiceRequest(company='005930',as_of='2026-10-23',prompt=prompt)).focus
    assert selected('삼성전자 실적만 리포트 생성')==['financials']
    excluded=selected('삼성전자 위험 요인 제외 리포트 생성')
    assert 'risks' not in excluded
    assert 'positives' in excluded and 'financials' in excluded
