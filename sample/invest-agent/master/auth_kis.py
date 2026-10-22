import os
import json
import tempfile
import time
import requests
from pathlib import Path
from dotenv import load_dotenv

# 1. auth.py 파일이 실제로 존재하는 디렉터리(내문서) 경로 구하기
BASE_DIR = Path(__file__).resolve().parent

# 2. auth.py와 같은 폴더에 있는 .env 파일을 명시적으로 로드
load_dotenv(BASE_DIR / ".env")

# 3. 환경변수 및 상수 정의
APP_KEY = os.environ.get("APP_KEY_REAL")
APP_SECRET = os.environ.get("APP_SECRET_REAL")
print("APP_KEY/APP_SECRET 로드됨:", bool(APP_KEY), bool(APP_SECRET))
BASE = "https://openapi.koreainvestment.com:9443"

# 4. 토큰 캐시 파일도 auth.py와 같은 폴더에 하나로 고정 관리
TOKEN_CACHE = BASE_DIR / "kis_token.json"

def get_access_token():
    # 키 누락 안전장치
    if not APP_KEY or not APP_SECRET:
        raise ValueError(f"API 키를 찾을 수 없습니다. {BASE_DIR}/.env 파일을 확인하세요.")

    # 1) 캐시 파일이 있고 만료 전이면 그대로 재사용
    if TOKEN_CACHE.exists():
        try:
            with open(TOKEN_CACHE, "r", encoding="utf-8") as f:
                cache = json.load(f)
            if cache.get("expires_at", 0) - 60 > time.time():
                return cache["access_token"]
        except (json.JSONDecodeError, KeyError):
            pass  # 캐시 파일이 손상되었으면 무시하고 새로 발급

    # 2) 없거나 만료됐으면 새로 발급
    url = f"{BASE}/oauth2/tokenP"
    body = {
        "grant_type": "client_credentials",
        "appkey": APP_KEY,
        "appsecret": APP_SECRET,
    }
    res = requests.post(url, json=body, headers={"content-type": "application/json"})
    res.raise_for_status()
    data = res.json()

    token = data["access_token"]
    expires_at = time.time() + int(data.get("expires_in", 86400))

    # auth.py 폴더에 토큰 캐시 저장 (소유자만 읽기, 끊긴 쓰기 방지용 임시파일 교체)
    fd, tmp_name = tempfile.mkstemp(dir=TOKEN_CACHE.parent, prefix=".kis-token-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"access_token": token, "expires_at": expires_at}, f)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, TOKEN_CACHE)
    except Exception:
        os.unlink(tmp_name)
        raise

    return token
if __name__ == "__main__":
    print("token 발급/재사용 완료 (길이:", len(get_access_token()), ")")
