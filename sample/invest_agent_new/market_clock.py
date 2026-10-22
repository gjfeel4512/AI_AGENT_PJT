"""서울 시각·캘린더로 업무 시간대를 판단한다. 실제 데이터 시각/거래소는 별도로 확인한다."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from execution_trace import traced
import re


@traced('market_clock.py · parse_market_time')
def parse_market_time(value, *, now=None):
    """HH:MM은 오늘의 한국시간으로 설정한다. pass는 실제 시계 사용(None)."""
    value = value.strip()
    if value.casefold() == 'pass':
        return None
    if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', value):
        raise ValueError('시간은 HH:MM 형식(예: 08:30, 15:25) 또는 pass로 입력하세요.')
    current = now or datetime.now(ZoneInfo('Asia/Seoul'))
    if current.tzinfo is None:
        raise ValueError('시간대가 있는 now가 필요합니다')
    hour, minute = map(int, value.split(':'))
    return current.astimezone(ZoneInfo('Asia/Seoul')).replace(
        hour=hour, minute=minute, second=0, microsecond=0)


@traced('market_clock.py · quote_context')
def quote_context(calendar, policy, *, now=None, venue='KRX', product='stock'):
    now = now or datetime.now(ZoneInfo('Asia/Seoul'))
    if now.tzinfo is None:
        raise ValueError('시간대가 있는 now가 필요합니다')
    now = now.astimezone(ZoneInfo('Asia/Seoul'))
    today = now.strftime('%Y%m%d')
    row = calendar.get(today)
    if not row or row.get(policy['calendar_flag']) not in ('Y', 'N'):
        return {'status':'missing_calendar','today':today,'notice':f'{today} 개장일 자료가 없어 가격 기준일을 추측하지 않습니다.'}
    opened = row[policy['calendar_flag']] == 'Y'
    minute = now.hour * 60 + now.minute
    def mins(text):
        h,m=map(int,text.split(':'));return h*60+m
    session = next(s for s in policy['sessions'] if
        (mins(s['start']) <= minute < mins(s['end']) if mins(s['start']) < mins(s['end']) else
         minute >= mins(s['start']) or minute < mins(s['end'])))
    requires_previous = not opened or session['date_rule']=='previous_open' or (
        session['id']=='closed' and now.hour < 5)
    basis = today
    if requires_previous:
        cursor=now.date()-timedelta(days=1)
        while True:
            candidate=cursor.strftime('%Y%m%d')
            previous_row=calendar.get(candidate)
            if not previous_row or previous_row.get(policy['calendar_flag']) not in ('Y','N'):
                return {'status':'missing_calendar','today':today,
                        'notice':f'{candidate} 개장일 자료가 없어 직전 개장일을 확정하지 않습니다. 전년도 등 추가 자료가 필요할 수 있습니다.'}
            if previous_row[policy['calendar_flag']]=='Y':
                basis=candidate
                break
            cursor-=timedelta(days=1)
    requested_venue=venue
    if venue=='AUTO':
        venue=session['venue'] if opened and product=='stock' else 'KRX'
    notice = session['notice'] if opened else f'오늘은 휴장일입니다. 가장 가까운 과거 개장일은 {basis}입니다.'
    if opened and requires_previous:
        notice += f' 직전 개장일: {basis}.'
    # 사용자의 시간표는 안내용이다. KRX 조회를 NXT 가격이라고 단정하지 않는다.
    if opened and session['venue'] != venue:
        notice += f' 현재 API 조회는 {venue} 기준이며 위 시간대 안내가 가격의 거래소를 바꾸지는 않습니다.'
    return {'status':'ready','timezone':'Asia/Seoul','checked_at':now.isoformat(), 'today':today,
            'is_open':opened,'is_business_day':row.get('bzdy_yn'), 'session':session['id'] if opened else 'holiday',
            'venue':venue,'requested_venue':requested_venue,'reference_business_date':basis, 'date_source':'calendar_inferred',
            'observed_at':None,'notice':notice,
            'verification':'실제 가격 기준일·체결시각은 API 응답/별도 기준일 근거 확인 전 확정하지 않습니다.'}
