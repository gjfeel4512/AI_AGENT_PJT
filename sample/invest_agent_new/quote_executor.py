"""선택적으로 사용하는 읽기 전용 시세 HTTP 실행기. 주문 endpoint는 호출하지 않는다."""
from datetime import datetime
from decimal import Decimal
import json
from zoneinfo import ZoneInfo

import requests

from execution_trace import traced
from master.auth_kis import BASE
from quote_tools import check_quote_outputs, prepare_quote


@traced('quote_executor.py · render_orderbook')
def render_orderbook(book):
    """API에서 추출한 같은 단계의 가격·잔량을 나란히 표시한다. 가격은 원, 잔량은 주."""
    lines = ['| 단계 | 매도호가(원) | 매수호가(원) | 매도호가잔량(주) | 매수호가잔량(주) |',
             '| --- | ---: | ---: | ---: | ---: |']
    columns = [book[key] for key in ('ask_prices', 'bid_prices', 'ask_sizes', 'bid_sizes')]
    if any(len(column) != 10 for column in columns):
        raise ValueError('호가 표에는 가격·잔량 각각 10단계가 필요합니다')
    for level, values in enumerate(zip(*columns), start=1):
        lines.append('| ' + str(level) + ' | ' + ' | '.join(format(Decimal(v), ',f') for v in values) + ' |')
    return '\n'.join(lines)


@traced('quote_executor.py · request_quote / KIS GET')
def request_quote(api_id, api, params, *, auth, session):
    """비밀 헤더는 추적 입력으로 넘기지 않고 이 함수 안에서만 생성한다."""
    response = session.get(BASE + api['path'], params=params,
                           headers=auth.headers(api['tr_id']), timeout=(10, 30))
    response.raise_for_status()
    return response.json()


@traced('quote_executor.py · execute_quote')
def execute_quote(task, onto, prepared, *, auth, session=requests, max_calls=8):
    if prepared.get('status')!='prepared_only':
        raise ValueError('시세 준비가 완료되지 않았습니다')
    canonical=prepare_quote(task,onto,now=datetime.fromisoformat(prepared['price_context']['checked_at']))
    expected=[(c['api_id'],c['params']) for c in canonical.get('calls',[])]
    if canonical['status']!='prepared_only' or [(c['api_id'],c['params']) for c in prepared['calls']]!=expected:
        raise ValueError('시세 실행 입력이 ontology와 종목/출력 요청에 맞지 않습니다')
    prepared=prepared | canonical
    responses, executed = {}, []
    queue=list(prepared['calls'])
    while queue:
        call=queue.pop(0)
        api_id=call['api_id']
        if api_id in responses:
            continue
        if len(executed)>=max_calls:
            break
        # 전달받은 임의 URL은 쓰지 않고 검증된 ontology의 조회 경로만 사용한다.
        api=onto.capabilities[api_id]
        if not api.get('outputs') or api.get('method')!='GET' or '/quotations/' not in api['path']:
            raise ValueError('등록된 읽기 전용 시세 API만 실행할 수 있습니다')
        responses[api_id]=request_quote(api_id,api,call['params'],auth=auth,session=session)
        executed.append({'api_id':api_id,'path':api['path'],'tr_id':api['tr_id'],'params':call['params'],
                         'retrieved_at':datetime.now(ZoneInfo('Asia/Seoul')).isoformat()})
        if not queue:
            inspected=check_quote_outputs(task,onto,prepared,responses)
            queue.extend(inspected['supplemental_calls'])
    inspected=check_quote_outputs(task,onto,prepared,responses)
    if inspected['missing_outputs']:
        return prepared | {'status':'missing_outputs','executed_calls':executed,'response_check':inspected,
                           'answer':'시세 응답에 필요한 항목이 없습니다: '+', '.join(inspected['missing_outputs'])}
    labels={field:words[0] for field,words in onto.quote_policy['field_aliases'].items()}
    lines=[]
    tables={}
    for field,item in inspected['values'].items():
        value=item['value']
        if field == 'orderbook':
            tables[field]=render_orderbook(value)
            lines.append('호가 (1~10단계)\n\n' + tables[field] + '\n')
            continue
        if isinstance(value,(dict,list)):value=json.dumps(value,ensure_ascii=False)
        lines.append(f"{labels.get(field,field)}: {value} {item.get('unit') or ''}")
    return prepared | {'status':'queried','executed_calls':executed,'response_check':inspected,
                       'tables':tables, 'answer':'\n'.join(lines),
                       'note':'조회 근거는 response_check에 보관하고 고객 답변은 종합 LLM이 작성합니다.'}
