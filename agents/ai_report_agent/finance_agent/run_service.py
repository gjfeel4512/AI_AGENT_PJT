"""프로젝트 전용 의존성으로 localhost API를 실행한다."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if sys.version_info[:2] == (3, 12) and sys.prefix == sys.base_prefix:
    sys.path.insert(0, str(ROOT / '.deps'))

if __name__ == '__main__':
    from app.settings import load_project_env
    load_project_env()
    import uvicorn
    uvicorn.run('app.service:app', host='127.0.0.1', port=8000)
