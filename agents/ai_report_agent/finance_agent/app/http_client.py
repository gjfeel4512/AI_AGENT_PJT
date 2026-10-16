"""HTTP 상한과 디스크 캐시. URL/헤더/키/원본 오류를 로그에 노출하지 않는다."""
import hashlib
import json
import time
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.error import URLError
from .harness import LimitExceeded
from .settings import DataLimits

class ProviderError(OSError):
    pass

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class HttpClient:
    def __init__(self, limits=None, cache=None):
        self.limits = limits or DataLimits.from_env()
        self.cache = cache or Path(__file__).resolve().parents[1] / 'data/cache/http'
        self.calls = 0
        self.cache_hits = 0
        self.warnings = []

    def get(self, url, params=None, headers=None, ttl=None, allow_redirects=True):
        # 캐시 이름에는 키를 포함하지 않고 자격증명 해시로 계정을 구분한다.
        params, headers = params or {}, headers or {}
        request_url = url + ('?' + urlencode(params) if params else '')
        digest = hashlib.sha256(json.dumps([request_url, headers, allow_redirects], sort_keys=True).encode()).hexdigest()
        path = self.cache / (digest + '.bin')
        ttl = self.limits.cache_ttl if ttl is None else ttl
        if ttl and path.exists() and time.time() - path.stat().st_mtime < ttl:
            self.cache_hits += 1
            return path.read_bytes()
        if self.calls >= self.limits.http_calls:
            raise LimitExceeded('HTTP 요청 상한 초과')
        if urlparse(url).scheme != 'https':
            raise ProviderError('HTTPS 주소만 허용')
        self.calls += 1
        try:
            opener = urlopen if allow_redirects else build_opener(NoRedirect()).open
            with opener(Request(request_url, headers={'User-Agent': 'FinanceLearningAgent/0.2', **headers}),
                         timeout=self.limits.timeout) as response:
                data = response.read(self.limits.response_bytes + 1)
            if len(data) > self.limits.response_bytes:
                raise ProviderError('응답 크기 상한 초과')
        except (URLError, TimeoutError, OSError):
            raise ProviderError('자료 제공자 연결 실패(상세 URL/자격증명은 생략)') from None
        self.cache.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix('.tmp')
        temp.write_bytes(data)
        temp.replace(path)
        return data

    def json(self, url, params=None, headers=None):
        try:
            return json.loads(self.get(url, params, headers))
        except (UnicodeError, json.JSONDecodeError):
            raise ProviderError('제공자 JSON 응답 형식 오류') from None
