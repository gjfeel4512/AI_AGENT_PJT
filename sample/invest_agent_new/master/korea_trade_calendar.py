"""국내휴장일 API를 연속 조회하여 CSV로 저장한다. 영업일/개장일을 구분한다.

앱 시작마다 실제 갱신한다. 단독 load_calendar는 저장된 CSV만 읽고 통신하지 않는다.
KIS 공식 문서는 원장 부하 때문에 가급적 하루 1회 호출을 권장한다.
"""
if __name__ == '__main__':
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datetime import date, datetime, timedelta
from pathlib import Path
import time
from zoneinfo import ZoneInfo

import requests
from master.auth_kis import BASE, KisAuth
from master.io_utils import read_csv, write_csv

PATH = '/uapi/domestic-stock/v1/quotations/chk-holiday'
TR_ID = 'CTCA0903R'
BASE_DIR = Path(__file__).resolve().parent
FIELDS = ['bass_dt', 'wday_dvsn_cd', 'bzdy_yn', 'tr_day_yn', 'opnd_yn', 'sttl_day_yn']


from execution_trace import traced

def seoul_today():
    return datetime.now(ZoneInfo('Asia/Seoul')).date()


@traced('master/korea_trade_calendar.py · fetch_holidays')
def fetch_holidays(bass_dt, end_dt, *, auth, session=requests, max_pages=30, pause=0.3):
    start = datetime.strptime(bass_dt, '%Y%m%d').date()
    end = datetime.strptime(end_dt, '%Y%m%d').date()
    if end < start or max_pages < 1:
        raise ValueError('잘못된 조회 범위 또는 페이지 제한')
    rows, contexts = {}, set()
    fk = nk = cont = ''
    for page in range(max_pages):
        response = session.get(BASE + PATH, params={'BASS_DT': bass_dt, 'CTX_AREA_FK': fk, 'CTX_AREA_NK': nk},
            headers=auth.headers(TR_ID, cont), timeout=(10, 30))
        response.raise_for_status()
        body = response.json()
        if body.get('rt_cd') != '0':
            # 인증정보나 서버 원문 전체를 로그에 남기지 않는다.
            raise RuntimeError(f"KIS 영업일 조회 실패: {body.get('msg_cd', 'unknown')}")
        output = body.get('output') or []
        if isinstance(output, dict):
            output = [output]
        if not output:
            raise RuntimeError('영업일 응답이 비어 있습니다')
        for row in output:
            day = row.get('bass_dt', '')
            datetime.strptime(day, '%Y%m%d')
            if any(row.get(k) not in ('Y', 'N') for k in FIELDS[2:]):
                raise ValueError('영업일 응답의 날짜 구분값이 유효하지 않습니다')
            if day in rows and rows[day] != row:
                raise ValueError('같은 날짜의 영업일 응답이 서로 다릅니다')
            rows[day] = row
        continuation = response.headers.get('tr_cont', '').strip()
        if max(rows) >= end_dt or continuation not in ('F', 'M'):
            break
        fk, nk = (body.get('ctx_area_fk') or '').strip(), (body.get('ctx_area_nk') or '').strip()
        if not (fk or nk) or (fk, nk) in contexts:
            raise RuntimeError('영업일 연속조회 키가 없거나 반복됩니다')
        contexts.add((fk, nk))
        cont = 'N'
        time.sleep(pause)
    else:
        raise RuntimeError('영업일 최대 페이지 초과: 불완전한 데이터를 저장하지 않습니다')
    result = {day: row for day, row in rows.items() if bass_dt <= day <= end_dt}
    expected = {(start + timedelta(days=n)).strftime('%Y%m%d') for n in range((end - start).days + 1)}
    if set(result) != expected:
        raise RuntimeError('영업일 조회 범위에 누락된 날짜가 있습니다')
    return [result[day] for day in sorted(result)]


@traced('master/korea_trade_calendar.py · refresh_calendar')
def refresh_calendar(directory, *, auth, year=None, session=requests, pause=0.3):
    year = year or seoul_today().year
    rows = fetch_holidays(f'{year}0101', f'{year}1231', auth=auth, session=session, pause=pause)
    write_csv(Path(directory) / 'calendar.csv', rows, FIELDS)
    return len(rows)


def load_calendar(year=None, *, directory=BASE_DIR):
    year = year or seoul_today().year
    rows = read_csv(Path(directory) / 'calendar.csv')
    result = {r['bass_dt']: r for r in rows if r['bass_dt'].startswith(str(year))}
    if not result:
        raise LookupError(f'{year}년 캘린더가 없습니다. 먼저 프로젝트 시작 갱신을 실행하세요')
    return result


# --- 캘린더 활용 헬퍼 -------------------------------------------------------

def is_open(date, calendar=None):
    """개장일이면 True. 주문 가능 여부는 opnd_yn 으로 판단하라는 게 KIS 안내다."""
    calendar = load_calendar(int(date[:4])) if calendar is None else calendar
    row = calendar.get(date)
    if row is None:
        raise LookupError(f'{date}가 캘린더 범위에 없습니다')
    return row['opnd_yn'] == 'Y'


def prev_open_day(date, calendar=None):
    """date 이전(당일 제외)의 가장 가까운 개장일."""
    calendar = load_calendar(int(date[:4])) if calendar is None else calendar
    for d in sorted((d for d in calendar if d < date), reverse=True):
        if calendar[d]["opnd_yn"] == "Y":
            return d
    return None


def next_open_day(date, calendar=None):
    """date 이후(당일 제외)의 가장 가까운 개장일."""
    calendar = load_calendar(int(date[:4])) if calendar is None else calendar
    for d in sorted(d for d in calendar if d > date):
        if calendar[d]["opnd_yn"] == "Y":
            return d
    return None


# wday_dvsn_cd: 01=일 02=월 03=화 04=수 05=목 06=금 07=토
WDAY = {"01": "일", "02": "월", "03": "화", "04": "수", "05": "목", "06": "금", "07": "토"}
WEEKEND = ("01", "07")  # 일요일, 토요일


SETTLE_LAG = 2  # 국내주식 결제주기 T+2


def trade_date_for_settlement(settle_dt, calendar=None, lag=SETTLE_LAG, strict=True):
    """settle_dt를 결제일로 하는 매매일(= D-2 개장일)을 돌려준다.

    국내주식은 T+2 결제라, 매매일 T에 체결된 거래의 대금/주식은 2 개장일 뒤에 오간다.
    이 함수는 그 반대 방향으로, 결제일에서 거슬러 올라가 매매일을 찾는다.

    "영업일"이 아니라 "개장일(opnd_yn)"로 세는 점이 중요하다.
    연말 휴장일(예: 20261231)은 bzdy_yn=Y 인 은행 영업일이지만 증시는 쉬므로
    bzdy_yn 으로 세면 하루가 밀린다.

    Args:
        settle_dt: 결제일 (YYYYMMDD)
        lag: 결제주기. 국내주식 2, 필요하면 1이나 0으로 바꿔 쓴다.
        strict: True면 settle_dt가 실제 결제일(sttl_day_yn=Y)인지 먼저 검증한다.

    Returns:
        매매일 (YYYYMMDD)

    Raises:
        ValueError: settle_dt가 결제일이 아닐 때 (strict=True)
        LookupError: 캘린더에 없는 날짜이거나, D-2가 캐시 범위를 벗어날 때

    Example:
        >>> trade_date_for_settlement("20260220")   # 설 연휴 끼면 일주일 전
        '20260213'
    """
    calendar = load_calendar(int(settle_dt[:4])) if calendar is None else calendar

    if lag < 0:
        raise ValueError('lag는 0 이상이어야 합니다')
    if lag == 0:
        if settle_dt not in calendar:
            raise LookupError('캘린더 범위 밖 날짜')
        if strict and calendar[settle_dt]['sttl_day_yn'] != 'Y':
            raise ValueError('결제일이 아닙니다')
        return settle_dt
    row = calendar.get(settle_dt)
    if row is None:
        raise LookupError(
            f"{settle_dt}가 캘린더에 없습니다 "
            f"(보유 범위 {min(calendar, default='없음')}~{max(calendar, default='없음')})"
        )
    if strict and row["sttl_day_yn"] != "Y":
        raise ValueError(f"{settle_dt}는 결제일이 아닙니다 (휴장일/주말)")

    # settle_dt 이전의 개장일을 가까운 순으로 나열 → lag번째가 매매일
    earlier = sorted(
        (d for d, r in calendar.items() if d < settle_dt and r["opnd_yn"] == "Y"),
        reverse=True,
    )
    if len(earlier) < lag:
        raise LookupError(
            f"{settle_dt} 기준 {lag}개장일 전이 캐시 범위를 벗어납니다 "
            f"(보유 범위 {min(calendar, default='없음')}~{max(calendar, default='없음')}, 직전 연도 캘린더 필요)"
        )
    return earlier[lag - 1]


def settlement_date_for_trade(trade_dt, calendar=None, lag=SETTLE_LAG, strict=True):
    """trade_date_for_settlement 의 역방향. 매매일 -> 결제일(T+2)."""
    calendar = load_calendar(int(trade_dt[:4])) if calendar is None else calendar

    if lag < 0:
        raise ValueError('lag는 0 이상이어야 합니다')
    if lag == 0:
        if trade_dt not in calendar:
            raise LookupError('캘린더 범위 밖 날짜')
        if strict and calendar[trade_dt]['opnd_yn'] != 'Y':
            raise ValueError('개장일이 아닙니다')
        return trade_dt
    row = calendar.get(trade_dt)
    if row is None:
        raise LookupError(
            f"{trade_dt}가 캘린더에 없습니다 "
            f"(보유 범위 {min(calendar, default='없음')}~{max(calendar, default='없음')})"
        )
    if strict and row["opnd_yn"] != "Y":
        raise ValueError(f"{trade_dt}는 개장일이 아닙니다 (휴장일/주말)")

    later = sorted(
        d for d, r in calendar.items() if d > trade_dt and r["sttl_day_yn"] == "Y"
    )
    if len(later) < lag:
        raise LookupError(
            f"{trade_dt} 기준 {lag}개장일 뒤가 캐시 범위를 벗어납니다 "
            f"(보유 범위 {min(calendar, default='없음')}~{max(calendar, default='없음')}, 다음 연도 캘린더 필요)"
        )
    return later[lag - 1]


def closed_days(calendar=None):
    """주말을 뺀 휴장일(= 공휴일·임시휴장)만 추린다."""
    calendar = load_calendar() if calendar is None else calendar
    return [
        d for d, r in sorted(calendar.items())
        if r["opnd_yn"] == "N" and r["wday_dvsn_cd"] not in WEEKEND
    ]


if __name__ == '__main__':
    auth = KisAuth.from_env()
    auth.refresh()
    print(f'영업일 갱신: {refresh_calendar(BASE_DIR, auth=auth)}건')
