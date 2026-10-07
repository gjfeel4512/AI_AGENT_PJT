"""아주 단순한 .env 로더 (python-dotenv 없이). 이미 설정된 환경변수는 덮어쓰지 않는다."""
from __future__ import annotations

import os
from pathlib import Path


def load_env(path: str = ".env") -> None:
    env_file = Path(path)
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        if value:
            os.environ.setdefault(key.strip(), value)
