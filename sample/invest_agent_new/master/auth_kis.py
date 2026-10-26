"""사용자 원본 get_access_token의 파일 캐시 재사용 절차를 유지하는 KIS 인증.

유효한 kis_token.json → 재사용, 없거나 만료 → 발급·저장. 사용자 요청으로 토큰은 터미널에 출력한다.
"""
if __name__ == '__main__':
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import os
import json
import hashlib
import time
from tempfile import NamedTemporaryFile
from pathlib import Path

import requests
from dotenv import load_dotenv

BASE = 'https://openapi.koreainvestment.com:9443'
ENV_PATH = Path(__file__).resolve().parents[2] / '.env'  # sample/.env
TOKEN_CACHE = Path(__file__).resolve().parent / 'kis_token.json'


class KisAuth:
    def __init__(self, app_key, app_secret, *, session=requests, cache_path=None):
        if not app_key or not app_secret:
            raise ValueError('sample/.env의 APP_KEY_REAL / APP_SECRET_REAL을 확인하세요')
        self._app_key = app_key
        self._app_secret = app_secret
        self._session = session
        self._token = None
        self._expires_at = 0
        self._cache_path = Path(cache_path) if cache_path is not None else TOKEN_CACHE
        self._key_id = hashlib.sha256((app_key + '\0' + app_secret).encode()).hexdigest()
        self.token_source = None

    @classmethod
    def from_env(cls, *, session=requests, cache_path=None):
        # EKS에선 KIS_CREDENTIALS_SECRET_ARN(IRSA로 Secrets Manager 접근)을 쓰고, 로컬은
        # sample/.env의 APP_KEY_REAL/APP_SECRET_REAL을 쓴다(pipeline/dart_client.py의
        # DART_API_KEY_SECRET_ARN과 같은 패턴 - 컨테이너 이미지에 평문 키를 안 구움).
        secret_arn = os.environ.get('KIS_CREDENTIALS_SECRET_ARN')
        if secret_arn:
            import boto3
            client = boto3.client('secretsmanager')
            payload = json.loads(client.get_secret_value(SecretId=secret_arn)['SecretString'])
            return cls(payload.get('APP_KEY_REAL'), payload.get('APP_SECRET_REAL'),
                       session=session, cache_path=cache_path)
        load_dotenv(ENV_PATH, override=False)
        return cls(os.getenv('APP_KEY_REAL'), os.getenv('APP_SECRET_REAL'), session=session, cache_path=cache_path)

    def get_access_token(self):
        """원본과 동일하게 만료 60초 전까지 파일 캐시를 재사용한다."""
        if self._token and self._expires_at - 60 > time.time():
            self.token_source = 'memory'
            print('[KIS 토큰 · 메모리 재사용]', flush=True)
            return self._token
        try:
            with self._cache_path.open(encoding='utf-8') as f:
                cache = json.load(f)
            # 원본의 access_token/expires_at 두 필드 캐시도 읽을 수 있다.
            if (isinstance(cache, dict) and cache.get('key_id', self._key_id) == self._key_id
                    and isinstance(cache.get('access_token'), str) and cache['access_token']
                    and float(cache.get('expires_at', 0)) - 60 > time.time()):
                self._token = cache['access_token']
                self._expires_at = float(cache['expires_at'])
                self.token_source = 'file_cache'
                print('[KIS 토큰 · 파일 캐시 재사용]', flush=True)
                return self._token
        except (OSError, ValueError, TypeError):
            pass  # 원본처럼 누락·손상·만료 캐시는 새 발급으로 복구한다.
        return self.refresh()

    def refresh(self):
        """명시적 강제 재발급. 일반 시작·헤더 생성에서는 get_access_token을 사용한다."""
        response = self._session.post(f'{BASE}/oauth2/tokenP', json={
            'grant_type': 'client_credentials', 'appkey': self._app_key,
            'appsecret': self._app_secret}, headers={'content-type': 'application/json'}, timeout=(10, 30))
        response.raise_for_status()
        body = response.json()
        token = body.get('access_token')
        if not isinstance(token, str) or not token:
            raise RuntimeError('KIS 토큰 발급 실패: 서버가 access_token을 반환하지 않았습니다')
        self._token = token
        self._expires_at = time.time() + int(body.get('expires_in', 86400))
        self._cache_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            # 소유자만 읽는 임시 파일을 완성한 뒤 교체하여 중간에 끊긴 JSON을 방지한다.
            with NamedTemporaryFile(mode='w', encoding='utf-8', dir=self._cache_path.parent,
                                    prefix='.kis-token-', delete=False) as f:
                temporary = Path(f.name)
                json.dump({'access_token': token, 'expires_at': self._expires_at,
                           'key_id': self._key_id}, f)
            temporary.replace(self._cache_path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        self.token_source = 'issued'
        print('[KIS 토큰 · 신규 발급]', flush=True)
        return token

    def headers(self, tr_id, tr_cont=''):
        self.get_access_token()
        return {'content-type': 'application/json; charset=utf-8',
                'authorization': f'Bearer {self._token}', 'appkey': self._app_key,
                'appsecret': self._app_secret, 'tr_id': tr_id, 'custtype': 'P', 'tr_cont': tr_cont}


def get_access_token():
    """원본 모듈의 함수 호출 방식도 유지한다."""
    return KisAuth.from_env().get_access_token()


if __name__ == '__main__':
    get_access_token()
    print('KIS 토큰 준비 완료')
