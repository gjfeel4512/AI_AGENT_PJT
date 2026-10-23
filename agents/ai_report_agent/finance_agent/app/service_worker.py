"""서비스 전용 무료 실행 자식 프로세스. stdout/stderr는 공개하지 않는다."""
import json
import os
import sys
from pathlib import Path
from .graph import run
from .harness import LimitExceeded
from .models import TemplateModel, MockModel, BedrockModel
from .settings import load_project_env
from .request_planner import ServiceRequest, plan, FocusedModel
from .paid_execution import RecordedPaidModel
from .harness import Limits
from .service_records import write_json


def main():
    directory = Path(sys.argv[1])
    payload = json.loads((directory / 'request.json').read_text(encoding='utf-8'))
    service_request = plan(ServiceRequest.model_validate(payload))
    mode = service_request.mode
    result_path = directory / 'worker.json'
    def progress(counts):
        write_json(directory / 'progress.json', counts)
    try:
        # 요청 문장/분석 초점을 검색 계획까지 전달한다.
        request = service_request
        if mode == 'mock':
            model = MockModel()
            if service_request.focus:
                model = FocusedModel(model, service_request.focus)
            result = run(request, directory, model=model, observer=progress)
        else:
            load_project_env()
            if mode == 'public':
                from .public_provider import PublicProvider
                provider = PublicProvider()
            elif mode == 'live':
                from .live_provider import LiveProvider
                provider = LiveProvider(upstream=service_request.upstream) if service_request.upstream else LiveProvider()
            else:
                raise ValueError('unsupported mode')
            model = TemplateModel()
            if service_request.writer == 'bedrock':
                if os.environ.get('FINANCE_ENABLE_PAID_SERVICE') != '1':
                    raise ValueError('유료 실행 비활성화')
                model = RecordedPaidModel(BedrockModel(focus=service_request.focus), directory)
            if service_request.focus:
                model = FocusedModel(model, service_request.focus)
            limits = Limits.from_env(writer=service_request.writer)
            if service_request.writer == 'bedrock':
                limits.llm_calls = min(limits.llm_calls, 4)
            result = run(request, directory, provider=provider, model=model, mode=mode, observer=progress, limits=limits)
        payload = {'report': result['report'].model_dump(mode='json')}
    except Exception as error:
        code = 'limit_exceeded' if isinstance(error, LimitExceeded) else (
            'invalid_report' if isinstance(error, ValueError) else 'execution_failed')
        payload = {'error_code': code}
        if isinstance(error, LimitExceeded):
            payload['limit_resource'] = error.resource
    result_path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')


if __name__ == '__main__':
    main()
