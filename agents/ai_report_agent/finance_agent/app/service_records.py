"""실행 결과와 요청 키 기록. 원자적 생성으로 프로세스 간 중복도 방지한다."""
import hashlib
import json
import re
import time
from uuid import uuid4


def write_json(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    # Windows 동기화/백신이 대상 파일을 잠깐 잡고 있어도 기존 기록을
    # 유지하며 제한된 횟수만 원자적 교체를 재시도한다.
    for attempt in range(5):
        try:
            temporary.replace(path)
            break
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.02 * (attempt+1))


def claim(root, key, payload):
    if key is None:
        return uuid4().hex, False
    if not re.fullmatch(r'[A-Za-z0-9_-]{8,100}', key):
        raise ValueError('요청 키 형식이 올바르지 않습니다.')
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    index = root / '_requests' / hashlib.sha256(key.encode()).hexdigest()
    index.parent.mkdir(parents=True, exist_ok=True)
    try:
        index.mkdir()
    except FileExistsError:
        try:
            entry = json.loads((index / 'claim.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            raise ValueError('요청 접수 여부를 확인 중입니다. 같은 요청 키를 유지해 다시 확인해 주세요.') from None
        if entry['fingerprint'] != fingerprint:
            raise ValueError('이미 다른 내용으로 사용한 요청 키입니다.')
        return entry['run_id'], True
    run_id = uuid4().hex
    write_json(index / 'claim.json', {'run_id': run_id, 'fingerprint': fingerprint})
    return run_id, False


def valid_run_id(value):
    return bool(re.fullmatch(r'[0-9a-f]{32}', value))
