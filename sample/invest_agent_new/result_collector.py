"""모든 담당의 성공·실패·미연결 결과를 모아 답변에 필요한 근거만 선별한다."""
from execution_trace import traced


@traced('result_collector.py · api_result_payload')
def api_result_payload(task,result,onto):
    labels={key:words[0] for key,words in onto.quote_policy['field_aliases'].items()}
    context=result.get('price_context',{});checked=result.get('response_check',{})
    item={'entity':task.entity,'request':task.question,'status':result['status'],
          'requested_fields':result.get('requested_fields',task.quote.requested_fields if task.quote else []),
          'values':{key:{'label':labels.get(key,key),**{name:value.get(name) for name in ('value','unit','observed_at')}}
                    for key,value in checked.get('values',{}).items()},
          'tables':result.get('tables',{}),'source':'한국투자증권' if result.get('executed_calls') else None,
          'retrieved_at':[call['retrieved_at'] for call in result.get('executed_calls',[])],
          'market':{key:context.get(key) for key in ('timezone','is_open','session','venue','reference_business_date')},
          'session_description':context.get('notice'),'test_market_time':result.get('test_market_time'),
          'missing_fields':checked.get('missing_outputs',[]),
          'issue':None if result['status']=='queried' else result.get('error') or result.get('answer') or
                  result.get('clarifications') or result.get('errors') or result.get('unsupported')}
    if task.history:
        item['history']={'rows':result.get('history_rows',[]),'row_count':result.get('row_count',0),
            'columns':{key:{'label':spec['label'],'unit':spec.get('unit')} for key,spec in result.get('columns',{}).items()},
            **{key:result.get(key) for key in ('window','coverage','warnings','date_source','series','interval')}}
    return item


@traced('result_collector.py · collect_results')
def collect_results(plan,results,onto):
    collected=[];notes=list(plan.notes)
    for task in plan.tasks:
        result=results.get(task.id,{'status':'not_executed','answer':plan.refusal or '작업이 실행되지 않았습니다.'})
        notes.extend(result.get('notes',[]))
        dependencies={dep:results.get(dep,{}).get('status','not_executed') for dep in task.depends_on}
        items=result.get('items',[])
        if items:
            for entry in items:
                value=api_result_payload(entry['task'],entry['result'],onto)
                collected.append({'service':task.service,'dependency_statuses':dependencies,**value})
        else:
            collected.append({'service':task.service,'request':task.question,'status':result['status'],
                              'issue':result.get('answer') or result.get('error') or result.get('unsupported')
                                      or result.get('clarifications'),
                              'dependency_statuses':dependencies})
        if task.service=='report':
            collected[-1].update(report_available=isinstance(result.get('report'),dict),
                                 publication=result.get('publication'))
        # 일부 확인 사항도 성공한 items와 별도로 보존한다.
        for issue in result.get('clarifications',[]) if items else []:
            collected.append({'service':task.service,'request':task.question,'status':'needs_input','issue':issue})
        if items and result.get('unsupported'):
            collected.append({'service':task.service,'request':task.question,'status':'unsupported','issue':result['unsupported']})
    return {'results':collected,'notes':list(dict.fromkeys(notes)),'clarifications':plan.clarifications,'refusal':plan.refusal}
