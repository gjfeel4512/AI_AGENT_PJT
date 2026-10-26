"""오프라인 실행 진입점. 전체 실행 시간을 넘으면 자식 프로세스를 종료한다."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent

def main():
    seconds = float(os.environ.get('FINANCE_MAX_SECONDS', '30'))
    if seconds <= 0:
        raise SystemExit('FINANCE_MAX_SECONDS는 양수여야 합니다')
    # 별도 설치(.deps)는 이 프로젝트에서만 사용한다. 일반 venv 설치도 가능하다.
    code = ('import sys, runpy; '
            f'sys.path.insert(0, {str(ROOT)!r}); '
            f'sys.path.insert(0, {str(ROOT / ".deps")!r}) if sys.version_info[:2] == (3, 12) and sys.prefix == sys.base_prefix else None; '
            'sys.argv = ["steps.step1_mock", *sys.argv[1:]]; '
            'runpy.run_module("steps.step1_mock", run_name="__main__")')
    try:
        result = subprocess.run([sys.executable, '-c', code, *sys.argv[1:]], cwd=ROOT,
                                timeout=seconds, check=False)
    except subprocess.TimeoutExpired:
        raise SystemExit('실행 시간 상한 초과: 프로세스 종료')
    raise SystemExit(result.returncode)

if __name__ == '__main__':
    main()
