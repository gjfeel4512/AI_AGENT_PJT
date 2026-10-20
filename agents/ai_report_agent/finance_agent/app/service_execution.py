"""실행 시간 상한을 넘긴 자식 프로세스를 종료하고 수집한다."""
import json
import os
from pathlib import Path
import subprocess
import sys
from .harness import Limits, LimitExceeded
from .schemas import Report
from .settings import load_project_env

ROOT = Path(__file__).resolve().parents[1]


class ExecutionFailed(RuntimeError):
    pass


class ExecutionTimeout(RuntimeError):
    pass


def execute(request, directory):
    load_project_env()
    timeout = Limits.from_env(writer=request.writer).seconds
    input_path = directory / 'request.json'
    input_path.write_text(request.model_dump_json(), encoding='utf-8')
    code = ('import sys,runpy; '
            f'sys.path.insert(0,{str(ROOT)!r}); '
            f'sys.path.insert(0,{str(ROOT / ".deps")!r}) if sys.version_info[:2]==(3,12) and sys.prefix==sys.base_prefix else None; '
            'runpy.run_module("app.service_worker",run_name="__main__")')
    environment = dict(os.environ)
    environment.update(LANGSMITH_TRACING='false', LANGCHAIN_TRACING_V2='false', PYTHONUTF8='1')
    try:
        subprocess.run([sys.executable, '-c', code, str(directory.resolve())],
                       cwd=ROOT, env=environment, timeout=timeout, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        result = json.loads((directory / 'worker.json').read_text(encoding='utf-8'))
    except subprocess.TimeoutExpired:
        # subprocess.run은 시간 초과 시 kill 후 wait까지 수행한다.
        raise ExecutionTimeout() from None
    except (subprocess.CalledProcessError, OSError, ValueError):
        raise ExecutionFailed() from None
    finally:
        input_path.unlink(missing_ok=True)
    if 'error_code' in result:
        if result['error_code'] == 'limit_exceeded':
            raise LimitExceeded('worker budget exceeded', resource=result.get('limit_resource', 'unknown'))
        if result['error_code'] == 'invalid_report':
            raise ValueError('worker validation failed')
        raise ExecutionFailed()
    return {'report': Report.model_validate(result['report'])}
