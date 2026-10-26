"""Build report input explicitly; never infer figures from an agent answer string.

The receiving report service validates against contracts/report-input-v1.schema.json.
This module performs no HTTP, DB or LLM calls.
"""
from copy import deepcopy
from datetime import date


def build_report_input(task, *, request_id: str, company_code: str, as_of: date,
                       dependency_results: dict, focus=(), news_days=7,
                       disclosure_days=90, writer='template', prompt=None):
    if task.service != 'report':
        raise ValueError('report 작업만 전달할 수 있습니다')
    if len(company_code) != 6 or not company_code.isascii() or not company_code.isdigit():
        raise ValueError('확정한 6자리 종목코드가 필요합니다')
    if not isinstance(as_of, date):
        raise ValueError('확정한 기준일이 필요합니다')
    upstream = []
    for task_id in task.depends_on:
        if task_id not in dependency_results:
            raise ValueError('선행 작업 결과가 없습니다: ' + task_id)
        result = dependency_results[task_id]
        # The dependency's adapter supplies this versioned block. Existing free-text
        # financial /ask answers must not be treated as verified financial figures.
        item = result.get('report_input')
        if item is None:
            raise ValueError('선행 결과에 구조화된 report_input이 없습니다: ' + task_id)
        if item.get('task_id') != task_id:
            raise ValueError('선행 작업 ID 불일치')
        upstream.append(deepcopy(item))
    return dict(schema_version='1.0', request_id=request_id, task_id=task.id,
                company=company_code, as_of=as_of.isoformat(), prompt=task.question if prompt is None else prompt,
                focus=list(focus), news_days=news_days, disclosure_days=disclosure_days,
                mode='live', writer=writer, persist_financials=False, upstream=upstream)


def prepare_report_dependencies(task,state,onto,company_code):
    """Preserve explicit typed blocks; adapt only verified API fields, never prose."""
    dependencies=deepcopy(state['results'])
    plan=state.get('plan')
    services={t.id:t.service for t in plan.tasks} if plan else {}
    for task_id in task.depends_on:
        result=dependencies.get(task_id)
        if result is None: continue
        if 'report_input' in result: continue
        service=services.get(task_id)
        if service not in ('api','financial'):
            raise ValueError('선행 작업 담당을 확인할 수 없습니다')
        block=dict(task_id=task_id,service=service,status='not_connected',financials=[],market_values=[],
                   note='출처·시각을 갖춘 구조화 숫자가 없어 일반 답변에서 수치를 추정하지 않았습니다.')
        if result.get('status') in ('failed','not_connected','needs_input'):
            block['status']=result['status']
        if service=='api' and result.get('status') not in ('failed','not_connected','needs_input'):
            for entry in result.get('items',[]):
                value=entry['result']
                if value.get('status') not in ('queried','missing_outputs'): continue
                calls={c['api_id']:c for c in value.get('executed_calls',[])}
                for metric,field in value.get('response_check',{}).get('values',{}).items():
                    call=calls.get(field.get('api_id'))
                    if not call or call.get('params',{}).get('FID_INPUT_ISCD')!=company_code: continue
                    # A retrieval timestamp must not be invented as observation time.
                    if field.get('observed_at') is None or field.get('unit') is None or field.get('value') is None: continue
                    api=onto.capabilities.get(field['api_id'],{})
                    if not api.get('path','').startswith('/uapi/'): continue
                    block['market_values'].append(dict(company_code=company_code,metric=metric,
                        value=field['value'],unit=field['unit'],observed_at=field['observed_at'],
                        source=dict(source_id='KIS-'+field['api_id']+'-'+metric,
                            url='https://openapi.koreainvestment.com:9443'+api['path'],provider='kis',
                            published_at=call['retrieved_at'])))
            if block['market_values']:
                block.update(status='partial',note='관측 시각·출처가 확인된 시장 값만 전달했습니다.')
        result['report_input']=block
    return dependencies
