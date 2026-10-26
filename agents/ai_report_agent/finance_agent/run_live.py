"""2단계 전체 시간 상한 실행 진입점."""
import os
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parent

def main():
    sys.path.insert(0,str(ROOT/'.deps')) if sys.version_info[:2]==(3,12) and sys.prefix==sys.base_prefix else None
    from app.settings import load_project_env
    load_project_env()
    timeout=float(os.environ.get('FINANCE_MAX_SECONDS','30'))
    if timeout<=0:
        raise SystemExit('FINANCE_MAX_SECONDS는 양수여야 합니다')
    code=('import sys,runpy; '
          f'sys.path.insert(0,{str(ROOT)!r}); '
          f'sys.path.insert(0,{str(ROOT/".deps")!r}) if sys.version_info[:2]==(3,12) and sys.prefix==sys.base_prefix else None; '
          'sys.argv=["steps.step2_live",*sys.argv[1:]]; runpy.run_module("steps.step2_live",run_name="__main__")')
    environment=dict(os.environ)
    environment['LANGSMITH_TRACING']='false'
    environment['LANGCHAIN_TRACING_V2']='false'
    environment['PYTHONUTF8']='1'
    try:
        result=subprocess.run([sys.executable,'-c',code,*sys.argv[1:]],cwd=ROOT,env=environment,timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SystemExit('실행 시간 상한 초과: 프로세스 종료')
    raise SystemExit(result.returncode)

if __name__=='__main__':
    main()
