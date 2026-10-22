"""등록된 history GET 실행·페이지 수집·응답 일시 필터·열 선택. 임의 URL/코드는 받지 않는다."""
from datetime import datetime, timedelta, time
from decimal import Decimal, InvalidOperation
import json
import time as clock
from zoneinfo import ZoneInfo

import requests
from execution_trace import traced
from master.auth_kis import BASE
from history_tools import prepare_history

SEOUL=ZoneInfo('Asia/Seoul')


@traced('history_executor.py · request_history / KIS GET')
def request_history(api_id,api,params,*,auth,session,continuation=''):
    response=session.get(BASE+api['path'],params=params,headers=auth.headers(api['tr_id'],continuation),timeout=(10,30))
    response.raise_for_status()
    body=response.json()
    if not isinstance(body,dict) or str(body.get('rt_cd'))!='0':
        raise ValueError(f"history API 실패: {body.get('msg_cd') if isinstance(body,dict) else 'invalid_body'}")
    return {'body':body,'next':response.headers.get('tr_cont','')}


def number(value,spec,row):
    if value is None or str(value).strip()=='':return None
    try:
        n=Decimal(str(value).replace(',',''))
        if not n.is_finite():return None
    except InvalidOperation:return None
    sign=str(row.get(spec.get('sign_field',''),'')).strip()
    if sign in ('1','2'):n=abs(n)
    elif sign in ('4','5'):n=-abs(n)
    elif sign=='3' and n!=0:return None
    return str(n)


@traced('history_executor.py · filter_history_rows')
def filter_history_rows(raw,api,prepared,*,observed_date):
    """날짜 없는 응답은 실제 요청일로만 한정한다. 고객의 과거 날짜를 붙이지 않는다."""
    meta=api['history'];window=prepared['window'];intraday=window['intraday']
    start=datetime.fromisoformat(window['start']);end=datetime.fromisoformat(window['end'])
    rows=[];warnings=[]
    for item in raw:
        if not isinstance(item,dict):continue
        day=item.get(meta['date_field']) if meta['date_field'] else observed_date
        hour=item.get(meta['time_field']) if meta['time_field'] else None
        try:
            d=datetime.strptime(str(day),'%Y%m%d')
            stamp=datetime.strptime(str(day)+str(hour).zfill(6),'%Y%m%d%H%M%S') if meta['time_field'] else d
        except (ValueError,TypeError):
            warnings.append('응답의 날짜/시간이 없거나 잘못된 행을 제외했습니다.');continue
        if intraday:
            if not start<=stamp<=end:continue
        elif not window['start_date']<=d.date().isoformat()<=window['end_date']:continue
        out={'date':d.date().isoformat()}
        if hour is not None:out['time']=stamp.time().isoformat()
        for key,spec in prepared['columns'].items():
            value=item.get(spec['field'])
            out[key]=str(value) if spec['type']=='string' and value is not None else number(value,spec,item)
        rows.append(out)
    return rows,list(dict.fromkeys(warnings))


def aggregate_price(rows,series,interval):
    """분→여러 분/시간봉: 시가 첫 값·고가 max·저가 min·종가 마지막·거래량 합계."""
    minutes=interval*(60 if series=='hour' else 1)
    if minutes==1:return rows
    buckets={}
    for row in sorted(rows,key=lambda r:(r['date'],r.get('time',''))):
        stamp=datetime.fromisoformat(row['date']+'T'+row['time'])
        minute=stamp.hour*60+stamp.minute
        key=(row['date'],(minute//minutes)*minutes)
        buckets.setdefault(key,[]).append(row)
    result=[]
    for (day,minute),group in buckets.items():
        row={'date':day,'time':f'{minute//60:02d}:{minute%60:02d}:00'}
        for field in group[0]:
            if field in ('date','time'):continue
            values=[Decimal(r[field]) for r in group if r.get(field) is not None]
            if len(values)!=len(group):row[field]=None;continue
            value=(max(values) if field=='high' else min(values) if field=='low' else sum(values) if field=='trade_volume' else
                   values[0] if field=='open' else values[-1])
            row[field]=str(value)
        result.append(row)
    return result


@traced('history_executor.py · execute_history')
def execute_history(task,onto,prepared,*,auth,session=requests,max_calls=None,pause=None,now=None):
    if prepared.get('status')!='prepared_only':raise ValueError('history 준비가 완료되지 않았습니다')
    canonical=prepare_history(task,onto,now=datetime.fromisoformat(prepared['prepared_at']))
    if canonical.get('status')!='prepared_only' or prepared['calls']!=canonical['calls']:
        raise ValueError('history 입력이 ontology·종목·기간 명세와 다릅니다')
    prepared=prepared|canonical;api_id=prepared['api'];api=onto.capabilities[api_id];meta=api['history']
    if api['method']!='GET' or '/quotations/' not in api['path']:raise ValueError('등록된 조회 API만 실행합니다')
    defaults=onto.history_policy['defaults'];limit=max_calls or defaults['max_calls']
    pause=defaults['pause_seconds'] if pause is None else pause
    actual=now or datetime.now(SEOUL)
    if actual.tzinfo is None:raise ValueError('시간대가 있는 now가 필요합니다')
    actual=actual.astimezone(SEOUL)
    observed_date=actual.strftime('%Y%m%d')
    params=dict(prepared['params']);continuation='';executed=[];raw=[];warnings=[];seen_pages=set();done=False
    lower=datetime.fromisoformat(prepared['window']['start'])
    lower_day=prepared['window']['start_date'].replace('-','')
    for _ in range(limit):
        received=request_history(api_id,api,params,auth=auth,session=session,continuation=continuation)
        body=received['body'];page=body.get(meta['group'])
        if isinstance(page,dict):page=[page]
        if not isinstance(page,list):warnings.append('명세의 응답 배열이 없습니다.');break
        page=[r for r in page if isinstance(r,dict)]
        executed.append({'api_id':api_id,'params':dict(params),'retrieved_at':actual.isoformat() if now else datetime.now(SEOUL).isoformat()})
        fingerprint=json.dumps(page,sort_keys=True,ensure_ascii=False)
        if fingerprint in seen_pages:
            warnings.append('반복 응답으로 페이지 수집을 중단했습니다.');break
        seen_pages.add(fingerprint);raw.extend(page)
        mode=meta['pagination'];page_limit=meta['page_limit']
        if mode=='single':done=True;break
        if mode=='header':
            if received['next'] not in ('M','F'):done=True;break
            continuation='N'
        elif mode=='date_backward':
            dates=[r.get(meta['date_field']) for r in page if r.get(meta['date_field'])]
            if not dates:done=True;break
            oldest=min(dates)
            if oldest<=lower_day or (page_limit and len(page)<page_limit):done=True;break
            before=(datetime.strptime(oldest,'%Y%m%d')-timedelta(days=1)).strftime('%Y%m%d')
            if before>=params['FID_INPUT_DATE_2']:warnings.append('날짜 커서가 진행하지 않습니다.');break
            params['FID_INPUT_DATE_2']=before
        else:
            stamps=[]
            for row in page:
                try:stamps.append(datetime.strptime(str(row[meta['date_field']])+str(row[meta['time_field']]).zfill(6),'%Y%m%d%H%M%S'))
                except (ValueError,KeyError):continue
            if stamps and min(stamps)<=lower:done=True;break
            if stamps and page_limit and len(page)>=page_limit:
                before=min(stamps)-timedelta(seconds=1)
            elif mode=='datetime_backward':
                cursor=datetime.strptime(params['FID_INPUT_DATE_1'],'%Y%m%d').date()-timedelta(days=1)
                before=datetime.combine(cursor,time(23,59,59))
            else:done=True;break
            if before<lower:done=True;break
            if mode=='time_backward' and before.date()!=datetime.strptime(observed_date,'%Y%m%d').date():
                done=True;break
            params['FID_INPUT_HOUR_1']=before.strftime('%H%M%S')
            if mode=='datetime_backward':params['FID_INPUT_DATE_1']=before.strftime('%Y%m%d')
        if pause:clock.sleep(pause)
    if not done:warnings.append('호출 상한 또는 페이지 진행 문제로 전체 구간을 확보하지 못했습니다.')
    rows,parse_warnings=filter_history_rows(raw,api,prepared,observed_date=observed_date)
    warnings+=parse_warnings
    # 페이지 경계에서만 생기는 중복을 제거하되 서로 다른 체결/수량은 보존한다.
    unique={json.dumps(row,sort_keys=True):row for row in rows};rows=list(unique.values())
    rows.sort(key=lambda row:(row['date'],row.get('time','')))
    if task.history.data_type=='price' and task.history.series in ('minute','hour'):
        rows=aggregate_price(rows,task.history.series,task.history.interval)
    missing=sorted({field for row in rows for field in prepared['columns'] if row.get(field) is None})
    if missing:warnings.append('일부 행의 출력값이 없습니다: '+', '.join(missing))
    if task.history.data_type=='investor' and prepared['window']['end_date']==actual.date().isoformat():
        warnings.append('당일 투자자 매매동향은 집계 지연이 있을 수 있으며 장중 확정치가 아닙니다.')
    if any(spec.get('unit') is None and spec['type']=='decimal' for spec in prepared['columns'].values()):
        warnings.append('일부 금액 필드의 단위가 제공 명세에 없어 원/백만원으로 환산하지 않았습니다.')
    scope=meta['scope']
    if scope=='latest':warnings.append('날짜/종료시간 입력이 없는 최신 응답 범위만 조회했습니다.')
    max_rows=defaults['max_rows_to_answer'];total=len(rows)
    if total>max_rows:
        rows=rows[-max_rows:];warnings.append(f'총 {total}행 중 최근 {max_rows}행만 답변에 전달합니다. 전체 행은 trace에 기록됩니다.')
    status='queried' if rows and done and not missing and not parse_warnings and scope!='latest' and total<=max_rows else 'partial' if rows else 'no_data'
    coverage='latest_window' if scope=='latest' else 'available_rows' if done else 'partial'
    return prepared|{'status':status,'history_rows':rows,'row_count':total,'executed_calls':executed,
                     'columns':prepared['columns'],'coverage':coverage,'warnings':list(dict.fromkeys(warnings)),
                     'date_source':'response' if meta['date_field'] else 'request_day_inferred',
                     'answer':None if rows else '요청한 날짜·시간 구간에 해당하는 데이터가 API 응답에 없습니다.'}
