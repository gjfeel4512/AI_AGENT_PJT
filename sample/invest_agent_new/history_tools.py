"""history 기간 기본값·관계 검색·필수 입력 조립. 네트워크/LLM 호출 없음."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from execution_trace import traced
from master.lookup import MasterIndex, MasterLookupError
from relations import search_relations

SEOUL=ZoneInfo('Asia/Seoul')
PROVIDES={'price':'price','investor':'investor_flow','nav':'nav','program':'program_flow',
          'foreign_broker':'foreign_broker_flow','member':'member_flow','credit':'credit_balance'}


@traced('history_tools.py · history_intent')
def history_intent(task):
    h=task.history
    return {'business':['quote'],'target':['stock'],'cardinality':['single'],'product':[h.product],
            'price_kind':[{'price':'current'}.get(h.data_type,h.data_type)],'data_kind':['history'],
            'series':[h.series],'provides':[PROVIDES[h.data_type]],'time':['period'],'action':['inquire']}


@traced('history_tools.py · history_window')
def history_window(h,onto,now):
    defaults=onto.history_policy['defaults']
    day=h.end_date
    if day is None:
        day=now.date()
        while True:
            row=onto.calendar.get(day.strftime('%Y%m%d'))
            if not row or row.get('opnd_yn') not in ('Y','N'):
                raise ValueError('최근 개장일을 확인할 캘린더 자료가 없습니다.')
            if row['opnd_yn']=='Y':break
            day-=timedelta(days=1)
    start_day=h.start_date or day-timedelta(days=defaults['lookback_days'])
    end_clock=h.end_time or now.time().replace(tzinfo=None,microsecond=0)
    start_base=datetime.combine(start_day,end_clock)-timedelta(minutes=defaults['lookback_minutes'])
    start=datetime.combine(start_day,h.start_time) if h.start_time else (
        datetime.combine(start_day,start_base.time()) if h.start_date else start_base)
    end=datetime.combine(day,end_clock)
    intraday=h.series in ('time','minute','hour')
    if intraday:
        if start>end:raise ValueError('시작 일시가 종료 일시보다 늦습니다.')
    elif start_day>day:raise ValueError('시작일이 종료일보다 늦습니다.')
    if day>now.date():raise ValueError('미래 날짜의 history는 조회할 수 없습니다.')
    return {'start_date':(start.date() if intraday else start_day).isoformat(), 'end_date':day.isoformat(),
            'start_time':start.time().isoformat(),'end_time':end.time().isoformat(),
            'start':start.isoformat(),'end':end.isoformat(),'timezone':'Asia/Seoul',
            'date_defaulted':h.end_date is None,'start_date_defaulted':h.start_date is None,
            'time_defaulted':h.end_time is None,'start_time_defaulted':h.start_time is None,
            'intraday':intraday}


def history_params(api,stock,window,h):
    values={'venue':api['venues'][h.venue], 'start_date':window['start_date'].replace('-',''),
            'end_date':window['end_date'].replace('-',''),'end_time':window['end_time'].replace(':',''),
            'period_code':{'day':'D','week':'W','month':'M','year':'Y'}.get(h.series),
            'adjusted_code':'0' if h.adjusted else '1', 'daily_adjusted_code':'1' if h.adjusted else '0',
            'interval_seconds':str(h.interval*(3600 if h.series=='hour' else 60))}
    params={}
    for key,spec in api['inputs'].items():
        value=spec.get('const') if 'const' in spec else stock['stock_code'] if spec.get('from')=='master.stock_code' else values.get(spec.get('from','').removeprefix('history.'))
        if value is None and spec.get('required'):
            raise ValueError(f'{key}에 필요한 필수 입력이 없습니다.')
        if value is not None:params[key]=str(value)
    return params


@traced('history_tools.py · prepare_history')
def prepare_history(task,onto,*,now=None):
    now=now or datetime.now(SEOUL)
    if now.tzinfo is None:raise ValueError('시간대가 있는 now가 필요합니다')
    now=now.astimezone(SEOUL);h=task.history
    result={'task_id':task.id,'agent':'market','selection_source':'ontology_python',
            'classification':history_intent(task),'calls':[],'prepared_at':now.isoformat()}
    try:
        stock=MasterIndex(onto.stocks,onto.sectors).resolve(task.entity,'stock')
        if {'ST':'stock','EF':'etf'}.get(stock.get('group'))!=h.product:
            raise ValueError('CSV의 상품구분과 요청 상품이 다릅니다. 종목을 확인해주세요.')
        if h.data_type=='nav' and h.product!='etf':
            raise ValueError('이 프로젝트의 NAV history는 ETF 대상입니다.')
        window=history_window(h,onto,now)
    except (ValueError,MasterLookupError) as exc:
        return result|{'status':'needs_input','answer':str(exc)}
    result['window']=window
    if h.series in ('day','week','month','year','time') and h.interval!=1:
        return result|{'status':'unsupported','answer':'해당 주기의 여러 봉/체결 간격 집계는 아직 지원하지 않습니다.'}
    result['resolved_entity']={'name':stock['name'],'stock_code':stock['stock_code'],'product':h.product}
    routes=search_relations(onto,history_intent(task),agent='market');result['relations']=routes
    candidates=[]
    for match in routes['matches']:
        api=onto.capabilities[match['api_id']]
        if 'history' not in api:continue
        meta=api['history']
        if meta['data_type']!=h.data_type or h.series not in api['tags']['series'] or h.product not in api['tags']['product']:continue
        if meta['scope']=='today' and not (window['start_date']==window['end_date']==now.date().isoformat()):continue
        # AUTO는 통합 우선, 단일 거래소 API는 그 시장을 사용. 명시한 거래소는 바꾸지 않는다.
        if h.venue!='AUTO' and h.venue not in api['venues']:continue
        candidates.append((meta['priority'],match['api_id'],api))
    if not candidates:
        return result|{'status':'unsupported','answer':'해당 상품·데이터 종류·주기의 history API 실행 명세가 없습니다. spot 응답으로 대체하지 않습니다.'}
    _,api_id,api=min(candidates,key=lambda item:(item[0],item[1]))
    effective=h.model_copy(update={'venue':h.venue if h.venue!='AUTO' else (
        'INTEGRATED' if 'INTEGRATED' in api['venues'] else 'KRX')})
    if h.data_type=='nav' and h.series in ('minute','hour'):
        seconds=h.interval*(3600 if h.series=='hour' else 60)
        if seconds not in (60,180,300,600,900,1800,3600,7200):
            return result|{'status':'unsupported','answer':'NAV 분 추이의 해당 간격은 확인된 입력 범위가 아닙니다.'}
    if h.data_type!='price' and h.series in ('minute','hour') and h.data_type!='nav':
        return result|{'status':'unsupported','answer':'해당 API의 봉 집계 규칙이 확인되지 않았습니다.'}
    fields=h.requested_fields or api['default_fields']
    aliases={'price':'close' if 'price' not in api['columns'] else 'price',
             'close':'price' if 'close' not in api['columns'] else 'close',
             'volume':'trade_volume' if 'volume' not in api['columns'] else 'volume'}
    fields=list(dict.fromkeys(aliases.get(f,f) for f in fields))
    if h.data_type=='investor' and h.investor_types:
        fields=[f for f in fields if any(f.startswith(who+'_') for who in h.investor_types)]
    missing=set(fields)-api['columns'].keys()
    if missing or not fields:
        return result|{'status':'unsupported','answer':'요청 출력의 확인된 응답 필드가 없습니다: '+', '.join(sorted(missing))}
    params=history_params(api,stock,window,effective)
    result.update({'status':'prepared_only','api':api_id,'params':params,'requested_fields':fields,
                   'venue':effective.venue,'series':h.series,'interval':h.interval,
                   'calls':[{'api_id':api_id,'api_name':api['name'],'params':params}],
                   'columns':{f:api['columns'][f] for f in fields},
                   'answer':'history 조회 준비 완료. 실제 조회는 아직 실행하지 않았습니다.'})
    return result
