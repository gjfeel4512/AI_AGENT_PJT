"""단일 종목 시세의 관계 검색·필수 입력·요청 출력 커버리지 도구. HTTP 조회는 하지 않는다."""
from decimal import Decimal, InvalidOperation
from execution_trace import traced
from master.lookup import MasterIndex, MasterLookupError
from relations import search_relations
from market_clock import quote_context


@traced('quote_tools.py · quote_intent')
def quote_intent(task, *, supplementary=False):
    q = task.quote
    intent = {'target':[task.target], 'time':['period' if task.period.kind=='range' else 'realtime'],
              'action':['inquire']}
    for key in ('business','cardinality','product','data_kind','series'):
        intent[key] = [getattr(q,key)]
    if not supplementary:
        intent['price_kind'] = [q.price_kind]
        intent['trade_session'] = [q.trade_session]
        intent['provides'] = [task.provides]
    else:
        # 공급 정보/가격 종류가 다른 보완 API도 찾되 상품·종목수·데이터형·주기는 바꾸지 않는다.
        intent['provides'] = ['price','orderbook','expected_price','member_flow']
    return intent


@traced('quote_tools.py · _candidates')
def _candidates(task, onto, *, supplementary=False):
    intent = quote_intent(task, supplementary=supplementary)
    result = search_relations(onto,intent,agent=task.agent)
    # 세부축이 없는 기존 API를 허용하지 않는다. 관계 탐색의 힌트와 명세상 완전 지원은 구분한다.
    result['matches'] = [m for m in result['matches'] if onto.capabilities[m['api_id']].get('outputs') and
        all(key in onto.capabilities[m['api_id']]['tags'] for key in
            ('business','cardinality','product','data_kind','series'))]
    return result


@traced('quote_tools.py · required_inputs')
def required_inputs(api, stock, venue):
    params, missing, config = {}, [], []
    if not api.get('inputs'):
        return params, missing, ['API 입력 정의가 비어 있습니다']
    for key,spec in api.get('inputs',{}).items():
        if 'required' not in spec:
            config.append(f'{key}의 required 정의 누락')
            continue
        source = spec.get('from')
        if 'const' in spec:
            value = spec['const']
        elif source == 'master.stock_code':
            value = stock.get('stock_code')
        elif source == 'quote.venue_code':
            value = api.get('venues',{}).get(venue)
        else:
            value = None
        if spec['required'] and (value is None or value=='TODO' or (value=='' and 'const' not in spec)):
            missing.append({'input':key,'source':source,'question':f'{key} 입력에 필요한 조건({source})을 알려주세요.'})
        elif value is not None:
            if 'allowed' in spec and value not in spec['allowed']:
                config.append(f'{key} 허용값과 입력 출처가 다릅니다')
            params[key] = str(value)
    return params,missing,config


def _call(api_id, api, params):
    return {'api_id':api_id,'api_name':api['name'],'method':api.get('method','GET'),
            'path':api['path'],'tr_id':api['tr_id'],'params':params,'source':api['source']}


@traced('quote_tools.py · prepare_quote')
def prepare_quote(task, onto, *, now=None):
    q = task.quote
    if q is None:
        raise ValueError('시세 세부 분류 quote가 필요합니다')
    fields = list(q.requested_fields)
    if 'price' in fields:
        fields = list(dict.fromkeys([*fields, *onto.quote_policy.get('price_companions', [])]))
    classification = {key:getattr(q,key) for key in ('business','cardinality','product','price_kind','data_kind','series','trade_session')}
    classification['target']=task.target
    result = {'task_id':task.id,'agent':'market','classification':classification,
              'requested_fields':fields,'calls':[], 'clarifications':[]}
    if not q.requested_fields:
        return result | {'status':'needs_input','clarifications':['조회할 출력항목을 알려주세요.']}
    try:
        stock = MasterIndex(onto.stocks,onto.sectors).resolve(task.entity,'stock')
    except MasterLookupError as exc:
        return result | {'status':'needs_input','clarifications':[str(exc)]}
    product = {'ST':'stock','EF':'etf'}.get(stock.get('group'))
    if q.product != product:
        return result | {'status':'needs_input','clarifications':[
            f"{stock['name']}의 CSV 상품구분은 {product or '미확정'}입니다. 요청한 {q.product} 상품 종목을 확인해주세요."]}
    result['resolved_entity'] = {'name':stock['name'],'stock_code':stock['stock_code'],
                                 'product':product,'source':'master/stocks.csv'}
    context=quote_context(onto.calendar,onto.quote_policy,now=now,venue=q.venue,product=q.product)
    venue=context.get('venue','KRX' if q.venue=='AUTO' else q.venue)
    primary = _candidates(task,onto)
    supplements = _candidates(task,onto,supplementary=True)
    result['relations'] = primary
    result['supplementary_relations'] = supplements
    if not primary['matches']:
        return result | {'status':'unsupported','unsupported':'해당 업무 분류의 API 실행 명세가 아직 등록되지 않았습니다.'}
    requested = set(fields)
    covered, selected, mapping = set(), [], {}
    def supported(match):
        api=onto.capabilities[match['api_id']]
        return venue in api.get('venues',{})
    # 현재가·예상체결·회원사·ETF호가의 주 API를 먼저 선택한다. 출력이 겹쳐도 다른 주 API로 대체하지 않는다.
    choices = [m for m in primary['matches'] if supported(m)]
    if not choices:
        return result | {'status':'needs_input','clarifications':[f'{venue}를 지원하는 해당 API가 없습니다. 지원 거래소를 선택해주세요.']}
    chosen = sorted(choices,key=lambda m:(-len(requested & onto.capabilities[m['api_id']]['outputs'].keys()), m['api_id']))[0]
    selected.append(chosen['api_id'])
    covered.update(onto.capabilities[selected[0]]['outputs'])
    while requested - covered:
        extra = [m for m in supplements['matches'] if m['api_id'] not in selected and supported(m)
                 and (requested-covered) & onto.capabilities[m['api_id']]['outputs'].keys()]
        if not extra:
            return result | {'status':'unsupported','missing_outputs':sorted(requested-covered),
                             'unsupported':'요청 출력항목을 모두 제공하는 확인된 API 조합이 없습니다.'}
        match=max(extra,key=lambda m:len((requested-covered) & onto.capabilities[m['api_id']]['outputs'].keys()))
        selected.append(match['api_id']);covered.update(onto.capabilities[match['api_id']]['outputs'])
    calls=[]
    for api_id in selected:
        api=onto.capabilities[api_id]
        params,missing,config=required_inputs(api,stock,venue)
        if config:
            return result | {'status':'configuration_error','errors':config}
        if missing:
            return result | {'status':'needs_input','missing_inputs':missing,
                             'clarifications':[m['question'] for m in missing]}
        calls.append(_call(api_id,api,params))
        for field in fields:
            if field in api['outputs'] and field not in mapping:
                mapping[field]={'api_id':api_id,**api['outputs'][field]}
    if q.price_kind=='expected' and context['status']=='ready':
        context['notice']+=' 예상체결가의 유효 구간과 응답 기준시각을 별도로 확인해야 합니다.'
    result['price_context']=context
    if context['status']!='ready':
        return result | {'status':'missing_calendar','errors':[context['notice']]}
    return result | {'status':'prepared_only','calls':calls,'api':calls[0]['api_id'],'params':calls[0]['params'],'output_mapping':mapping,
        'required_inputs_checked':True,'header_requirements':onto.quote_policy['headers'],
        'notice':context['notice'], 'note':'API 선택·입력·출력 커버리지 검사 완료. 실제 가격 조회 및 기준일 확인은 미실행입니다.'}


def _value(body,path):
    value=body
    for key in path.split('.'):
        if not isinstance(value,dict):return None
        value=value.get(key)
    return value


def _decimal(value):
    if value is None or str(value).strip()=='':
        raise ValueError('응답값 없음')
    try:
        result=Decimal(str(value).replace(',',''))
    except InvalidOperation as exc:
        raise ValueError('숫자가 아닌 응답') from exc
    if not result.is_finite():raise ValueError('유한한 숫자가 아님')
    return str(result)


@traced('quote_tools.py · _extract')
def _extract(body,spec):
    if spec['type']=='decimal':
        result = _decimal(_value(body,spec['path']))
        if spec.get('sign_path'):
            sign = str(_value(body, spec['sign_path']) or '').strip()
            if sign in ('1', '2'):
                result = str(abs(Decimal(result)))
            elif sign in ('4', '5'):
                result = str(-abs(Decimal(result)))
            elif sign == '3':
                if Decimal(result) != 0:
                    raise ValueError('보합 부호와 등락 수치가 일치하지 않습니다')
            elif sign:
                raise ValueError('알 수 없는 전일대비 부호')
        if spec.get('positive') and Decimal(result)<=0:
            raise ValueError('체결가격이 없거나 유효한 양수 가격이 아닙니다')
        return result
    group=body.get(spec['group'])
    if not isinstance(group,dict):raise ValueError('출력 그룹 없음')
    if spec['type']=='orderbook':
        return {key:[_decimal(group.get(f)) for f in spec[key]]
                for key in ('ask_prices','bid_prices','ask_sizes','bid_sizes')}
    if spec['type']=='member_table':
        rows=[]
        for n in range(1,spec['depth']+1):
            row={key:group.get(spec[key].format(n=n)) for key in ('sell_name','buy_name','sell_volume','buy_volume')}
            if not row['sell_name'] and not row['buy_name']:continue
            for side in ('sell','buy'):
                if row[f'{side}_name']:row[f'{side}_volume']=_decimal(row[f'{side}_volume'])
            rows.append(row)
        if not rows:raise ValueError('회원사 데이터 없음')
        return rows
    raise ValueError('미지원 출력 형식')


@traced('quote_tools.py · check_quote_outputs')
def check_quote_outputs(task, onto, prepared, responses):
    """실제 응답을 주입해 출력 누락을 검사한다. 실패/빈 값은 0으로 바꾸지 않고 보완 호출을 제안한다."""
    if prepared.get('status')!='prepared_only':raise ValueError('준비 완료된 계획이 필요합니다')
    values, missing, errors = {}, [], []
    allowed={m['api_id'] for m in prepared['supplementary_relations']['matches']}
    allowed.update(c['api_id'] for c in prepared['calls'])
    for field,spec in prepared['output_mapping'].items():
        options=[spec]+[{'api_id':api_id,**onto.capabilities[api_id]['outputs'][field]}
                       for api_id in allowed if api_id!=spec['api_id'] and api_id in responses
                       and prepared['price_context']['venue'] in onto.capabilities[api_id].get('venues',{})
                       and field in onto.capabilities[api_id].get('outputs',{})]
        for option in options:
            body=responses.get(option['api_id'])
            try:
                if not isinstance(body,dict) or str(body.get('rt_cd'))!='0':raise ValueError('성공 응답 없음')
                values[field]={'value':_extract(body,option),'unit':option.get('unit'),
                               'api_id':option['api_id'],'observed_at':None}
                break
            except ValueError:
                continue
        else:
            missing.append(field);errors.append({'field':field,'reason':'성공 응답에 요청 출력값이 없거나 유효하지 않습니다'})
    # 명세상 지원하더라도 실제 응답에서 비어 있으면 다른 확인된 API를 찾는다.
    extras=[]
    stock=MasterIndex(onto.stocks,onto.sectors).resolve(task.entity,'stock')
    outstanding=set(missing)
    for match in prepared['supplementary_relations']['matches']:
        api_id=match['api_id'];api=onto.capabilities[api_id]
        if api_id in responses or not outstanding & api['outputs'].keys():continue
        if prepared['price_context']['venue'] not in api.get('venues',{}):continue
        params,needs,config=required_inputs(api,stock,prepared['price_context']['venue'])
        if not needs and not config:
            extras.append(_call(api_id,api,params));outstanding-=api['outputs'].keys()
    return {'status':'outputs_available' if not missing else 'needs_additional_calls' if extras else 'missing_outputs',
            'values':values,'missing_outputs':missing,'errors':errors,'supplemental_calls':extras,
            'date_verified':False,
            'notice':'가격 기준일은 시간표만으로 확정하지 않습니다. 실제 기준일·거래소 근거를 함께 확인해야 합니다.'}
