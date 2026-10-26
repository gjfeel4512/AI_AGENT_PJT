"""한 질문의 단계별 입출력을 JSONL로 기록한다. 금융 조회 실행 여부와는 무관하다."""
from __future__ import annotations

from contextvars import ContextVar
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from functools import wraps
import inspect
import json
import os
from pathlib import Path
import re
import sys
from time import perf_counter
from uuid import uuid4
from zoneinfo import ZoneInfo

_current = ContextVar('execution_trace', default=None)
_parent = ContextVar('execution_trace_parent', default=None)


def encode(value):
    """클라이언트 객체는 펼치지 않는다. Ontology는 원본 복사 대신 로딩 결과 목록을 기록한다."""
    if hasattr(value, 'model_dump'):
        return encode(value.model_dump(mode='json'))
    if type(value).__name__ == 'Ontology':
        return {'root': str(value.root), 'axes': list(value.axes),
                'agents': list(value.agents), 'api_ids': list(value.capabilities),
                'stock_count': len(value.stocks), 'sector_count': len(value.sectors),
                'calendar_days': len(value.calendar)}
    if is_dataclass(value):
        return encode(asdict(value))
    if isinstance(value, dict):
        return {str(k): '[REDACTED]' if re.search(r'api.?key|app.?key|authorization|password|secret|token', str(k), re.I)
                and k not in ('max_tokens', 'input_tokens', 'output_tokens') else encode(v)
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [encode(v) for v in value]
    if isinstance(value, (Path, date, datetime)):
        return str(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return f'<{type(value).__name__}>'


class ExecutionTrace:
    def __init__(self, directory, *, console=True):
        self.run_id = uuid4().hex
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(ZoneInfo('Asia/Seoul')).strftime('%Y%m%d-%H%M%S')
        self.path = directory / f'{stamp}-{self.run_id}.jsonl'
        self.console = console
        self.sequence = 0
        # 파일은 다른 사용자에게 읽기 권한을 부여하지 않고 생성한다.
        self._file = os.fdopen(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8')
        self._secrets = [v for k, v in os.environ.items()
                         if re.search(r'key|secret|password|token', k, re.I) and len(v) >= 8]

    def __enter__(self):
        self._token = _current.set(self)
        return self

    def __exit__(self, *exc):
        _current.reset(self._token)
        self._file.close()

    def write(self, event, stage, **fields):
        self.sequence += 1
        record = {'run_id': self.run_id, 'sequence': self.sequence,
                  'time': datetime.now(ZoneInfo('Asia/Seoul')).isoformat(),
                  'event': event, 'stage': stage, **fields}
        text = json.dumps(encode(record), ensure_ascii=False)
        for secret in self._secrets:
            text = text.replace(secret, '[REDACTED]')
        text = re.sub(r'sk-ant-[A-Za-z0-9_-]+', '[REDACTED]', text)
        self._file.write(text + '\n')
        self._file.flush()  # 오류가 발생해도 그 직전 단계까지 파일에 남긴다.
        if self.console:
            elapsed = f" {fields['duration_ms']:.1f}ms" if 'duration_ms' in fields else ''
            print(f'[TRACE {self.sequence:03d}] {event} {stage}{elapsed}', file=sys.stderr)


def traced(stage):
    """현재 추적 세션이 있을 때만 기록하며 원래 반환값/예외는 그대로 유지한다."""
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            trace = _current.get()
            if trace is None:
                return fn(*args, **kwargs)
            span_id = uuid4().hex
            parent = _parent.get()
            bound = inspect.signature(fn).bind(*args, **kwargs)
            inputs = {k: v for k, v in bound.arguments.items()
                      if k not in ('llm', 'client', 'auth', 'session', 'self', 'cls')}
            trace.write('start', stage, span_id=span_id, parent_span_id=parent, input=inputs)
            token = _parent.set(span_id)
            start = perf_counter()
            try:
                result = fn(*args, **kwargs)
                trace.write('end', stage, span_id=span_id, parent_span_id=parent,
                            duration_ms=(perf_counter()-start)*1000, output=result)
                return result
            except Exception as exc:
                trace.write('error', stage, span_id=span_id, parent_span_id=parent,
                            duration_ms=(perf_counter()-start)*1000,
                            error={'type': type(exc).__name__, 'message': str(exc)})
                raise
            finally:
                _parent.reset(token)
        return wrapped
    return decorate


def trace_event(stage, **fields):
    trace = _current.get()
    if trace:
        trace.write('event', stage, parent_span_id=_parent.get(), **fields)
