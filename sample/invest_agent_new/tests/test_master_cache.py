"""07:10 기준 영업일 갱신과 재사용: 실제 KIS 연결 없이 검증."""
from datetime import datetime
import json
import os
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from master.bootstrap import initialize_masters
from master.io_utils import read_csv, write_csv

SEOUL=ZoneInfo('Asia/Seoul')


def at(value):
    return datetime.fromisoformat(value).replace(tzinfo=SEOUL)


def stamp(directory,value):
    path=directory/'ready.json'
    data=json.loads(path.read_text());data['updated_at']=at(value).isoformat()
    path.write_text(json.dumps(data))


def setup_refresh(directory,events):
    def stocks(staging):
        events.append('stocks');rows=read_csv(directory/'stocks.csv')
        write_csv(staging/'stocks.csv',rows,list(rows[0]));return len(rows)
    def sectors(staging):
        events.append('sectors');rows=read_csv(directory/'upjong.csv')
        write_csv(staging/'upjong.csv',rows,list(rows[0]));return len(rows)
    def calendar(staging,**kwargs):
        events.append('calendar');rows=read_csv(directory/'calendar.csv')
        write_csv(staging/'calendar.csv',rows,list(rows[0]));return len(rows)
    return dict(auth=SimpleNamespace(get_access_token=lambda:None,token_source='file_cache'),
                stock_fn=stocks,sector_fn=sectors,calendar_fn=calendar)


@pytest.mark.parametrize('now,updated,reuse',[
    ('2026-10-21T07:09:59','2026-10-20T07:10:00',True),
    ('2026-10-21T07:10:00','2026-10-20T07:10:00',False),
    ('2026-10-21T14:00:00','2026-10-21T07:10:00',True),
    ('2026-10-21T07:10:00','2026-10-21T07:00:00',False),
    ('2026-10-24T12:00:00','2026-10-23T07:10:00',True),
    ('2026-10-26T07:09:00','2026-10-23T07:10:00',True),
    ('2026-10-26T07:10:00','2026-10-23T07:10:00',False),
])
def test_refresh_cycle(isolated_master_csv,now,updated,reuse,capsys):
    directory=isolated_master_csv/'master';stamp(directory,updated);events=[]
    result=initialize_masters(isolated_master_csv,now=at(now),**setup_refresh(directory,events))
    assert result['reused'] is reuse
    assert events==([] if reuse else ['stocks','sectors','calendar'])
    assert '마지막 생성:' in capsys.readouterr().out


def test_after_refresh_second_start_does_not_query_again(isolated_master_csv):
    directory=isolated_master_csv/'master';stamp(directory,'2026-10-20T07:10:00');events=[]
    kwargs=setup_refresh(directory,events)
    first=initialize_masters(isolated_master_csv,now=at('2026-10-21T07:10:00'),**kwargs)
    second=initialize_masters(isolated_master_csv,now=at('2026-10-21T15:00:00'),**kwargs)
    assert first['updated_at']==second['updated_at']
    assert second['reused'] and events==['stocks','sectors','calendar']


def test_holiday_skipped_and_mtime_fallback(isolated_master_csv):
    directory=isolated_master_csv/'master'
    rows=read_csv(directory/'calendar.csv')
    for row in rows:
        if row['bass_dt']=='20261021':row['opnd_yn']='N'
    write_csv(directory/'calendar.csv',rows,list(rows[0]))
    value=at('2026-10-20T08:00:00').timestamp()
    for name in ('stocks.csv','upjong.csv','calendar.csv'):os.utime(directory/name,(value,value))
    events=[]
    result=initialize_masters(isolated_master_csv,now=at('2026-10-21T12:00:00'),**setup_refresh(directory,events))
    assert result['reused'] and not events
    assert result['updated_at']==at('2026-10-20T08:00:00').isoformat()


def test_force_refresh_even_when_current(isolated_master_csv):
    directory=isolated_master_csv/'master';stamp(directory,'2026-10-21T08:00:00');events=[]
    result=initialize_masters(isolated_master_csv,now=at('2026-10-21T12:00:00'),force=True,
                              **setup_refresh(directory,events))
    assert not result['reused'] and events==['stocks','sectors','calendar']


def test_missing_file_is_not_reused(isolated_master_csv):
    from master.bootstrap import cached_masters
    directory=isolated_master_csv/'master';stamp(directory,'2026-10-21T08:00:00')
    (directory/'stocks.csv').unlink()
    result,reason=cached_masters(directory,at('2026-10-21T12:00:00'))
    assert result is None
