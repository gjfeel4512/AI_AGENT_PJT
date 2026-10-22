"""국내휴장일조회(CTCA0903R) 연속조회 + 연간 거래일 캘린더 캐시.

KIS 문서 경고: 이 API는 원장 서비스와 연동돼 있어 "가급적 1일 1회 호출"을 권장한다.
따라서 연간 데이터를 한 번 받아 JSON 파일로 캐싱해 두고, 이후에는 캐시를 읽어 쓴다.

연속조회(paging) 규칙
    최초 요청 : 헤더 tr_cont = ""   / CTX_AREA_FK = "", CTX_AREA_NK = ""
    응답      : 헤더 tr_cont 가 "F" 또는 "M" 이면 다음 페이지가 남아 있음
                                "D" 또는 "E" 이면 마지막 페이지
    다음 요청 : 헤더 tr_cont = "N"
                CTX_AREA_FK / CTX_AREA_NK 에 직전 응답 바디의
                ctx_area_fk / ctx_area_nk 값을 그대로 넣는다 (공백 패딩은 strip)
    한 페이지당 24건씩 내려오므로 1년치는 약 16페이지다.
"""

import json
import time
from pathlib import Path

import requests

from kis_api.auth import get_access_token, APP_KEY, APP_SECRET

BASE = "https://openapi.koreainvestment.com:9443"
PATH = "/uapi/domestic-stock/v1/quotations/chk-holiday"
TR_ID = "CTCA0903R"

# __file__ : 이 .py 파일이 놓여 있는 폴더
# resolve(): 절대 경로로 변환 (심볼릭 링크 등 처리)
# parent: 해당 폴더의 부모 폴더
BASE_DIR = Path(__file__).resolve().parent


def _headers(tr_cont=""):
    return {
        "content-type": "application/json; charset=utf-8",
        "authorization": f"Bearer {get_access_token()}",
        "appkey": APP_KEY,
        "appsecret": APP_SECRET,
        "tr_id": TR_ID,
        "custtype": "P",
        "tr_cont": tr_cont,
    }


def fetch_holidays(bass_dt, end_dt=None, max_pages=30, sleep=0.3, verbose=False):
    """bass_dt(YYYYMMDD)부터 연속조회로 휴장일 정보를 모아 리스트로 돌려준다.

    end_dt 를 주면 그 날짜를 넘어서는 순간 페이징을 멈추고 잘라낸다.
    max_pages 는 ctx 키가 갱신되지 않는 등의 이유로 루프가 끝나지 않을 때를 막는 안전장치.
    """
    rows = []
    fk = nk = ""
    tr_cont = ""  # 최초 요청은 공백

    for page in range(1, max_pages + 1):
        params = {"BASS_DT": bass_dt, "CTX_AREA_FK": fk, "CTX_AREA_NK": nk}
        # 주의: KIS 시세 API는 GET 쿼리스트링이다. json=params 로 보내면
        #       서버가 바디를 무시해 "APCA0005 기준일자항목을 확인하세요" 가 뜬다.
        res = requests.get(BASE + PATH, params=params, headers=_headers(tr_cont))
        res.raise_for_status()
        body = res.json()

        if body.get("rt_cd") != "0":
            raise RuntimeError(
                f"[{body.get('msg_cd')}] {body.get('msg1', '').strip()}"
            )

        page_rows = body.get("output", []) or []
        rows.extend(page_rows)

        next_cont = res.headers.get("tr_cont", "")
        if verbose:
            first = page_rows[0]["bass_dt"] if page_rows else "-"
            last = page_rows[-1]["bass_dt"] if page_rows else "-"
            print(f"  page {page:2d}: {first}~{last} ({len(page_rows)}건) tr_cont={next_cont}")

        if next_cont not in ("F", "M"):  # D/E 또는 공백이면 마지막 페이지
            break
        if end_dt and page_rows and page_rows[-1]["bass_dt"] >= end_dt:
            break

        # 다음 페이지 준비: 응답 바디의 ctx 값을 그대로 넘긴다 (뒤 공백 제거)
        fk = (body.get("ctx_area_fk") or "").strip()
        nk = (body.get("ctx_area_nk") or "").strip()
        tr_cont = "N"
        time.sleep(sleep)

    if end_dt:
        rows = [r for r in rows if r["bass_dt"] <= end_dt]
    return rows


def load_calendar(year=2026, refresh=False, verbose=False):
    """해당 연도 전체 캘린더를 dict(YYYYMMDD -> row)로 돌려준다. 캐시 우선."""
    cache = BASE_DIR / f"kr_calendar_{year}.json"

    if cache.exists() and not refresh:
        with open(cache, "r", encoding="utf-8") as f:
            return json.load(f)

    rows = fetch_holidays(f"{year}0101", end_dt=f"{year}1231", verbose=verbose)
    calendar = {r["bass_dt"]: r for r in rows}
    with open(cache, "w", encoding="utf-8") as f:
        json.dump(calendar, f, indent=2, ensure_ascii=False)
    return calendar


# --- 캘린더 활용 헬퍼 -------------------------------------------------------

def is_open(date, calendar=None):
    """개장일이면 True. 주문 가능 여부는 opnd_yn 으로 판단하라는 게 KIS 안내다."""
    calendar = calendar or load_calendar()
    row = calendar.get(date)
    return row is not None and row["opnd_yn"] == "Y"


def prev_open_day(date, calendar=None):
    """date 이전(당일 제외)의 가장 가까운 개장일."""
    calendar = calendar or load_calendar()
    for d in sorted((d for d in calendar if d < date), reverse=True):
        if calendar[d]["opnd_yn"] == "Y":
            return d
    return None


def next_open_day(date, calendar=None):
    """date 이후(당일 제외)의 가장 가까운 개장일."""
    calendar = calendar or load_calendar()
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
    calendar = calendar or load_calendar()

    row = calendar.get(settle_dt)
    if row is None:
        raise LookupError(
            f"{settle_dt}가 캘린더에 없습니다 "
            f"(보유 범위 {min(calendar)}~{max(calendar)})"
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
            f"(보유 범위 {min(calendar)}~{max(calendar)}, 직전 연도 캘린더 필요)"
        )
    return earlier[lag - 1]


def settlement_date_for_trade(trade_dt, calendar=None, lag=SETTLE_LAG, strict=True):
    """trade_date_for_settlement 의 역방향. 매매일 -> 결제일(T+2)."""
    calendar = calendar or load_calendar()

    row = calendar.get(trade_dt)
    if row is None:
        raise LookupError(
            f"{trade_dt}가 캘린더에 없습니다 "
            f"(보유 범위 {min(calendar)}~{max(calendar)})"
        )
    if strict and row["opnd_yn"] != "Y":
        raise ValueError(f"{trade_dt}는 개장일이 아닙니다 (휴장일/주말)")

    later = sorted(
        d for d, r in calendar.items() if d > trade_dt and r["sttl_day_yn"] == "Y"
    )
    if len(later) < lag:
        raise LookupError(
            f"{trade_dt} 기준 {lag}개장일 뒤가 캐시 범위를 벗어납니다 "
            f"(보유 범위 {min(calendar)}~{max(calendar)}, 다음 연도 캘린더 필요)"
        )
    return later[lag - 1]


def closed_days(calendar=None):
    """주말을 뺀 휴장일(= 공휴일·임시휴장)만 추린다."""
    calendar = calendar or load_calendar()
    return [
        d for d, r in sorted(calendar.items())
        if r["opnd_yn"] == "N" and r["wday_dvsn_cd"] not in WEEKEND
    ]


if __name__ == "__main__":
    cal = load_calendar(2026, refresh=True, verbose=True)
    print(f"\n총 {len(cal)}일  (개장일 {sum(1 for r in cal.values() if r['opnd_yn'] == 'Y')}일)")
    print("\n2026년 공휴일 휴장:")
    for d in closed_days(cal):
        print(f"  {d} ({WDAY[cal[d]['wday_dvsn_cd']]})")
