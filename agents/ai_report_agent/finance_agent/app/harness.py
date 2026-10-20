"""호출 전에 한도를 확인한다. 재시도도 같은 예산을 쓴다."""
import os
import time
from pydantic import Field
from .schemas import StrictModel

class LimitExceeded(RuntimeError):
    def __init__(self, message, resource=None):
        super().__init__(message)
        self.resource = resource or {
            '실행 시간 상한 초과': 'time',
            '도구 호출 상한 초과': 'tools',
            'LLM 호출 상한 초과 (재시도 포함)': 'llm',
            '수집 자료 수 상한 초과': 'documents',
            'HTTP 요청 상한 초과': 'http',
            '로컬 임베딩 호출 상한 초과': 'embeddings',
        }.get(message, 'unknown')

class Limits(StrictModel):
    llm_calls: int = Field(default=3, ge=0)
    tool_calls: int = Field(default=12, ge=0)
    documents: int = Field(default=30, ge=1)
    evidence_chars: int = Field(default=12000, ge=1)
    seconds: float = Field(default=30, gt=0)
    retrieval_rounds: int = Field(default=2, ge=1, le=3)

    @classmethod
    def from_env(cls, writer=None):
        names = {'llm_calls': 'MAX_LLM_CALLS', 'tool_calls': 'MAX_TOOL_CALLS',
                 'documents': 'MAX_DOCUMENTS', 'evidence_chars': 'MAX_EVIDENCE_CHARS',
                 'seconds': 'MAX_SECONDS', 'retrieval_rounds': 'MAX_RETRIEVAL_ROUNDS'}
        configured = {k: os.environ['FINANCE_' + v] for k, v in names.items()
                      if 'FINANCE_' + v in os.environ}
        if writer == 'bedrock':
            configured = {'llm_calls':4, 'evidence_chars':24000, 'seconds':300, **configured}
        return cls(**configured)

class Budget:
    def __init__(self, limits: Limits, observer=None):
        self.limits = limits
        self.started = time.monotonic()
        self.tool_calls = 0
        self.llm_calls = 0
        self.tools = []
        self.cache = {}
        self.cache_hits = 0
        self.document_ids = set()
        self.observer = observer
        self.notify()

    def notify(self):
        if self.observer:
            self.observer({'tool_calls': self.tool_calls, 'llm_calls': self.llm_calls,
                           'cache_hits': self.cache_hits, 'collected_documents': len(self.document_ids)})

    def check_time(self):
        if time.monotonic() - self.started >= self.limits.seconds:
            raise LimitExceeded('실행 시간 상한 초과')

    def tool(self, name, key, function):
        self.check_time()
        cache_key = (name, key)
        if cache_key in self.cache:
            self.cache_hits += 1
            self.notify()
            return self.cache[cache_key]
        if self.tool_calls >= self.limits.tool_calls:
            raise LimitExceeded('도구 호출 상한 초과')
        self.tool_calls += 1
        self.tools.append(name)
        self.notify()
        result = function()
        self.check_time()
        self.cache[cache_key] = result
        return result

    def model(self, function):
        self.check_time()
        if self.llm_calls >= self.limits.llm_calls:
            raise LimitExceeded('LLM 호출 상한 초과 (재시도 포함)')
        self.llm_calls += 1
        self.notify()
        result = function()
        self.check_time()
        return result

    def collect(self, documents):
        ids = self.document_ids | {d.source_id for d in documents}
        if len(ids) > self.limits.documents:
            raise LimitExceeded('수집 자료 수 상한 초과')
        self.document_ids = ids
        self.notify()
