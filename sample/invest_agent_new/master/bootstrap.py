"""개장일 07:10 이후 첫 시작에서 세 마스터 갱신, 같은 갱신 구간에서는 재사용.

임시 폴더에서 세 CSV를 모두 만든 뒤 활성 마스터를 교체한다. 실패하면 예전 세트를 사용해
질문 처리로 진행하지 않는다. manifest가 없거나 불일치하면 loader가 읽기를 거부한다.
"""
from datetime import datetime, time, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from master.auth_kis import KisAuth
from master.stock_code import refresh_stock_codes
from master.upjong import refresh_sector_codes
from master.korea_trade_calendar import refresh_calendar
from master.io_utils import read_csv


from execution_trace import traced

SEOUL = ZoneInfo('Asia/Seoul')
MASTER_FILES = ('stocks.csv', 'upjong.csv', 'calendar.csv')


@traced('master/bootstrap.py · cached_masters')
def cached_masters(directory, now):
    """세 파일·행수와 생성 시각을 확인하고 최근 도래한 개장일 07:10을 계산한다."""
    try:
        summary = json.loads((directory / 'ready.json').read_text(encoding='utf-8'))
        rows = [read_csv(directory / name) for name in MASTER_FILES]
        if [len(row) for row in rows] != [summary['stocks'], summary['sectors'], summary['calendar_days']] or not all(rows):
            return None, '마스터 파일 행수 또는 완료 기록 불일치'
        stamp = summary.get('updated_at')
        updated = datetime.fromisoformat(stamp) if stamp else datetime.fromtimestamp(
            min((directory / name).stat().st_mtime for name in MASTER_FILES), SEOUL)
        if updated.tzinfo is None:
            return None, '생성 시각의 시간대 정보 누락'
        updated = updated.astimezone(SEOUL)
        summary['updated_at'] = updated.isoformat()
        dates = {row['bass_dt']: row for row in rows[2]}
        # 연초 등 현재 날짜 자료가 없으면 캐시로 영업일을 추측하지 않고 갱신한다.
        if now.strftime('%Y%m%d') not in dates:
            return None, '오늘 날짜의 캘린더 자료 없음'
        day = now.date() if now.time() >= time(7, 10) else now.date() - timedelta(days=1)
        while True:
            row = dates.get(day.strftime('%Y%m%d'))
            if not row or row.get('opnd_yn') not in ('Y', 'N'):
                return None, '최근 개장일의 캘린더 자료 없음'
            if row['opnd_yn'] == 'Y':
                break
            day -= timedelta(days=1)
        due = datetime.combine(day, time(7, 10), tzinfo=SEOUL)
        if updated > now:
            return None, '마스터 생성 시각이 현재보다 미래'
        if updated < due:
            return None, f'새 개장일 갱신 기준 도래: {due.isoformat()}'
        return summary, f'갱신 기준 {due.strftime("%Y-%m-%d %H:%M")} 충족'
    except (OSError, ValueError, KeyError, TypeError):
        return None, '캐시가 없거나 생성 기록·CSV 손상'

@traced('master/bootstrap.py · prepare_token')
def prepare_token(auth):
    """토큰 자체는 반환하지 않아 추적 파일에 남기지 않는다."""
    auth.get_access_token()
    return {'status': 'ready', 'source': auth.token_source}


@traced('master/bootstrap.py · initialize_masters')
def initialize_masters(root, *, auth=None, stock_fn=refresh_stock_codes,
                       sector_fn=refresh_sector_codes, calendar_fn=refresh_calendar, now=None, force=False):
    directory = Path(root).resolve() / 'master'
    directory.mkdir(parents=True, exist_ok=True)
    current = now or datetime.now(SEOUL)
    if current.tzinfo is None:
        raise ValueError('시간대가 있는 now가 필요합니다')
    current = current.astimezone(SEOUL)
    auth = auth or KisAuth.from_env()
    print('[시작 1/4] KIS 저장 토큰 확인 (없거나 만료된 경우만 발급)', flush=True)
    prepare_token(auth)
    cached, reason = cached_masters(directory, current)
    if cached is not None and not force:
        print(f'[마스터 재사용] 마지막 생성: {cached["updated_at"]} (한국시간) · {reason}', flush=True)
        print(f'[시작 완료] 종목 {cached["stocks"]} · 업종 {cached["sectors"]} · 날짜 {cached["calendar_days"]}건', flush=True)
        return cached | {'reused': True, 'checked_at': current.isoformat()}
    print(f'[마스터 갱신] {"강제 갱신" if force else reason}', flush=True)
    with TemporaryDirectory(prefix='.refresh-', dir=directory) as staging:
        staging = Path(staging)
        print('[시작 2/4] 주식 종목코드 다운로드 및 CSV 저장', flush=True)
        stocks = stock_fn(staging)
        print('[시작 3/4] 업종코드 다운로드 및 CSV 저장', flush=True)
        sectors = sector_fn(staging)
        print('[시작 4/4] 올해 영업일 API 조회 및 CSV 저장', flush=True)
        days = calendar_fn(staging, auth=auth, year=current.year)
        if not all(count > 0 for count in (stocks, sectors, days)):
            raise ValueError('시작 마스터 중 비어 있는 데이터가 있습니다')
        # 도중 종료될 때 혼합된 세트를 사용하지 않게 commit 표시를 마지막에 만든다.
        manifest = directory / 'ready.json'
        manifest.unlink(missing_ok=True)
        for filename in ('stocks.csv', 'upjong.csv', 'calendar.csv'):
            (staging / filename).replace(directory / filename)
        summary = {'updated_at': (current if now is not None else datetime.now(SEOUL)).isoformat(),
                   'stocks': stocks, 'sectors': sectors, 'calendar_days': days}
        (staging / 'ready.json').write_text(json.dumps(summary, ensure_ascii=False), encoding='utf-8')
        (staging / 'ready.json').replace(manifest)
    print(f'[시작 완료] 종목 {stocks} · 업종 {sectors} · 날짜 {days}건', flush=True)
    print(f'[마스터 생성 완료] 마지막 생성: {summary["updated_at"]} (한국시간)', flush=True)
    return summary | {'reused': False, 'checked_at': current.isoformat()}
