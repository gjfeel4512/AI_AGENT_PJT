"""로컬 입력 앱과 실행별 결과 API. 실제 유료 운영은 기본 비활성화."""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header, Request as HTTPRequest
from fastapi.responses import FileResponse, JSONResponse, Response
from .service_execution import execute as isolated_execute, ExecutionTimeout
from .harness import LimitExceeded
from .schemas import Report
from .supervisor_input import SupervisorReportInput
from .request_planner import ServiceRequest, plan
from .service_records import claim, write_json, valid_run_id
from .output import markdown
from .publication import customer_report, customer_markdown

ROOT = Path(__file__).resolve().parents[1]


def paid_enabled():
    return os.environ.get('FINANCE_ENABLE_PAID_SERVICE') == '1'


def create_app(output_root=None, runner=None):
    root = Path(output_root) if output_root is not None else ROOT / 'outputs' / 'service'
    execute = runner or isolated_execute
    app = FastAPI(title='기업 분석 리포트')

    @app.get('/', include_in_schema=False)
    def home():
        return FileResponse(ROOT / 'web' / 'index.html')

    @app.get('/assets/{name}', include_in_schema=False)
    def asset(name: str):
        if name not in ('app.js', 'style.css'):
            raise HTTPException(404)
        return FileResponse(ROOT / 'web' / name)

    @app.post('/integration/report-input/validate', response_model=SupervisorReportInput)
    def validate_supervisor_input(request: SupervisorReportInput):
        """입력 계약 점검 전용. 자료 조회·DB 저장·AI 생성은 실행하지 않는다."""
        return request

    @app.get('/health')
    def health():
        return {'status': 'ok', 'modes': ['mock', 'public', 'live'], 'paid_execution_enabled': paid_enabled()}

    def stored(run_id):
        if not valid_run_id(run_id):
            raise HTTPException(404, detail='실행을 찾을 수 없습니다.')
        directory = root / run_id
        try:
            record = json.loads((directory / 'execution.json').read_text(encoding='utf-8'))
            report = Report.model_validate_json((directory / 'report.json').read_text(encoding='utf-8')) if record['status'] == 'succeeded' else None
        except FileNotFoundError:
            raise HTTPException(404, detail='실행을 찾을 수 없습니다.') from None
        except (OSError, ValueError, KeyError):
            raise HTTPException(503, detail='저장 결과를 읽을 수 없습니다.') from None
        return record, report

    @app.get('/reports/{run_id}')
    def get_report(run_id: str):
        record, report = stored(run_id)
        return {'run_id': run_id, 'status': record['status'], 'execution': record,
                'plan': record.get('plan'), 'report': report.model_dump(mode='json') if report else None}

    @app.get('/reports/{run_id}/download/{format}')
    def download(run_id: str, format: str):
        if format not in ('json', 'md'):
            raise HTTPException(404)
        _, report = stored(run_id)
        if report is None:
            raise HTTPException(409, detail='완료된 리포트가 없습니다.')
        body = report.model_dump_json(indent=2) if format == 'json' else markdown(report)
        return Response(body, media_type='application/json' if format == 'json' else 'text/markdown',
                        headers={'Content-Disposition': f'attachment; filename="{report.company_code}_{report.as_of}.{format}"'})

    @app.get('/examples/final')
    def example():
        report = Report.model_validate_json((ROOT / 'examples/final_paid/005930_2026-10-06.json').read_text(encoding='utf-8'))
        return {'report': report.model_dump(mode='json'), 'example': True, 'note': '저장된 과거 AI 결과 · 추가 호출 없음'}

    @app.post('/reports', status_code=201)
    def reports(request: ServiceRequest, http: HTTPRequest, idempotency_key: str | None = Header(default=None)):
        try:
            request = plan(request)
        except ValueError as error:
            raise HTTPException(422, detail=str(error)) from None
        if request.writer == 'bedrock':
            if not paid_enabled():
                raise HTTPException(403, detail='실제 유료 AI 생성은 현재 비활성화되어 있습니다.')
            if not idempotency_key:
                raise HTTPException(422, detail='AI 생성에는 중복 방지 요청 키가 필요합니다.')
            origin = http.headers.get('origin')
            if origin and origin != str(http.base_url).rstrip('/'):
                raise HTTPException(403, detail='다른 사이트의 유료 요청은 허용하지 않습니다.')
        try:
            run_id, reused = claim(root, idempotency_key, request.model_dump(mode='json'))
        except ValueError as error:
            raise HTTPException(409, detail=str(error)) from None
        except OSError:
            raise HTTPException(503, detail='요청을 저장할 수 없습니다.') from None
        if reused:
            try:
                record, report = stored(run_id)
            except HTTPException as error:
                if error.status_code != 404:
                    raise
                return JSONResponse({'run_id': run_id, 'status': 'running', 'reused': True}, status_code=202)
            if report:
                return {'run_id': run_id, 'report': report.model_dump(mode='json'), 'plan': record.get('plan'), 'reused': True}
            return JSONResponse({'run_id': run_id, 'status': record['status'], 'reused': True,
                                 'detail': {'error_code': record.get('error_code', 'execution_pending'),
                                            'limit_resource': record.get('limit_resource', 'unknown')}},
                                status_code=202 if record['status'] == 'running' else 409)

        directory = root / run_id
        started = time.monotonic()
        record = {'run_id': run_id, 'started_at': datetime.now(timezone.utc).isoformat(),
                  'mode': request.mode, 'status': 'running', 'tokens': None, 'paid_llm_calls': 0,
                  'plan': {'company': request.company, 'as_of': str(request.as_of),
                           'focus': request.focus, 'writer': request.writer,
                           'note': '지원 범위: 실적·주요 이슈·긍정·위험. 실적 표와 출처는 항상 보존.'}}

        def log():
            for filename, allowed in [('progress.json', ('tool_calls', 'llm_calls', 'cache_hits', 'collected_documents')),
                                      ('paid.json', ('paid_llm_calls',))]:
                try:
                    values = json.loads((directory / filename).read_text(encoding='utf-8'))
                    for key in allowed:
                        value = values.get(key)
                        if type(value) is int and value >= 0:
                            record[key] = value
                    if filename == 'progress.json':
                        record['counts_scope'] = 'last_checkpoint'
                    else:
                        record['paid_status'] = values.get('status', 'unknown')
                        record['tokens'] = values.get('tokens')
                        if record['paid_status'] == 'started' and record['status'] == 'failed':
                            record['paid_status'] = 'unknown'
                except (OSError, ValueError, AttributeError):
                    pass
            directory.mkdir(parents=True, exist_ok=True)
            write_json(directory / 'execution.json', record)

        try:
            log()
            result = execute(request, directory)
            report = result['report']
            write_json(directory / 'report.json', report.model_dump(mode='json'))
            record.update(status='succeeded', tokens=report.execution.tokens,
                          paid_llm_calls=report.execution.paid_llm_calls)
            record.update({key: getattr(report.execution, key) for key in
                           ('tool_calls', 'llm_calls', 'cache_hits', 'collected_documents')})
        except Exception as error:
            if isinstance(error, ExecutionTimeout):
                code, status = 'execution_timeout', 504
            elif isinstance(error, LimitExceeded):
                code, status = 'limit_exceeded', 429
            elif isinstance(error, ValueError):
                code, status = 'invalid_report', 422
            else:
                code, status = 'execution_failed', 500
            record.update(status='failed', error_code=code, elapsed_seconds=round(time.monotonic() - started, 4))
            if isinstance(error, LimitExceeded):
                record['limit_resource'] = error.resource
            try:
                log()
            except OSError:
                code, status = 'storage_unavailable', 503
            detail = {'run_id': run_id, 'error_code': code}
            if isinstance(error, LimitExceeded):
                detail['limit_resource'] = error.resource
            raise HTTPException(status_code=status, detail=detail) from None
        record['elapsed_seconds'] = round(time.monotonic() - started, 4)
        try:
            log()
        except OSError:
            raise HTTPException(status_code=503, detail={'run_id': run_id, 'error_code': 'storage_unavailable'}) from None
        return {'run_id': run_id, 'report': report.model_dump(mode='json'), 'plan': record['plan']}

    def customer_payload(report, run_id=None, status='succeeded', reused=False):
        delivery = customer_report(report) if report is not None else {
            'publication':{'status':'pending' if status=='running' else 'withheld', 'kind':'withheld',
                'title':'분석 결과 준비 중' if status=='running' else '리포트 제공 보류',
                'message':'자료를 확인하고 있습니다.' if status=='running' else '분석에 필요한 자료를 충분히 확인하지 못해 리포트 제공을 보류했습니다.'},
            'report':None}
        return {'run_id':run_id, 'status':status, 'reused':reused, **delivery}

    @app.get('/customer/reports/{run_id}')
    def customer_get(run_id: str):
        record, report = stored(run_id)
        return customer_payload(report,run_id,record['status'])

    @app.get('/customer/reports/{run_id}/download/{format}')
    def customer_download(run_id: str, format: str):
        if format not in ('json','md'):
            raise HTTPException(404)
        _, report = stored(run_id)
        delivery = customer_payload(report,run_id)
        if delivery['report'] is None:
            raise HTTPException(409, detail='제공 가능한 리포트가 아직 없습니다.')
        body = json.dumps(delivery,ensure_ascii=False,indent=2) if format=='json' else customer_markdown(delivery)
        return Response(body,media_type='application/json' if format=='json' else 'text/markdown',
            headers={'Content-Disposition':f'attachment; filename="{report.company_code}_{report.as_of}.{format}"'})

    @app.get('/customer/examples/final')
    def customer_example():
        result = example()
        return {**customer_payload(Report.model_validate(result['report'])), 'example':True}

    @app.post('/integration/reports', status_code=201)
    def integration_create(request: SupervisorReportInput, http: HTTPRequest):
        import hashlib
        # Routing task IDs can change when the Supervisor replans a retry.
        # One input request supports one report; reuse the original request ID.
        key=hashlib.sha256(('supervisor-report:'+request.request_id).encode()).hexdigest()
        service_request=ServiceRequest(company=request.company,as_of=request.as_of,
            prompt=request.prompt,focus=request.focus,news_days=request.news_days,
            disclosure_days=request.disclosure_days,mode=request.mode,writer=request.writer,upstream=request.upstream)
        return customer_create(service_request,http,key)

    @app.post('/customer/reports', status_code=201)
    def customer_create(request: ServiceRequest, http: HTTPRequest, idempotency_key: str | None = Header(default=None)):
        result = reports(request,http,idempotency_key)
        if isinstance(result,JSONResponse):
            data = json.loads(result.body)
            payload = customer_payload(None,data.get('run_id'),data.get('status','running'),data.get('reused',False))
            if data.get('detail'):
                payload['detail'] = data['detail']
            return JSONResponse(payload, status_code=result.status_code)
        return customer_payload(Report.model_validate(result['report']),result['run_id'],reused=result.get('reused',False))

    return app


app = create_app()
