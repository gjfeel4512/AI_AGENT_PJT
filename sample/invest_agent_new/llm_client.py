"""질문 분류·최종 답변 작성에 사용하는 LLM 호출과 추적."""
from execution_trace import traced


@traced("llm_client.py · call_llm / Anthropic messages.create")
def call_llm(llm, **request):
    """모델에 실제 전달한 프롬프트·스키마와 응답을 기록한다. SDK 클라이언트는 기록하지 않는다."""
    return llm.messages.create(**request)


def tool_definition(name,description,properties,required=()):
    return {'name':name,'description':description,'input_schema':{
        'type':'object','properties':properties,'required':list(required),'additionalProperties':False}}


def run_tool_agent(llm,model,*,system,payload,output_model,submit_name,tools=(),handlers=None,
                   validate=None,max_rounds=8):
    """각 역할은 독립 대화로 실행한다. 오류는 도구 결과로 되돌리고 실행 전에 검증한다."""
    import json
    from pydantic import ValidationError
    from execution_trace import trace_event
    messages=[{'role':'user','content':json.dumps(payload,ensure_ascii=False)}]
    definitions=[{'name':submit_name,'description':'검증할 최종 결과 제출','input_schema':output_model.model_json_schema()},*tools]
    handlers=handlers or {};consulted=[];last_error=None
    for attempt in range(1,max_rounds+1):
        response=call_llm(llm,model=model,max_tokens=6000,system=system,tools=definitions,messages=messages)
        blocks=[b for b in response.content if b.type=='tool_use']
        if len(blocks)>8:raise ValueError('한 응답의 도구 호출 상한은 8개입니다')
        if not blocks:
            messages.append({'role':'user','content':f'{submit_name} 또는 제공된 도구로 응답하세요.'})
            continue
        serialized=[b.model_dump(mode='json',exclude_none=True) if hasattr(b,'model_dump') else
                    {'type':'tool_use','id':b.id,'name':b.name,'input':b.input} for b in blocks]
        results=[]
        for block in blocks:
            try:
                if block.name==submit_name:
                    if len(blocks)!=1:raise ValueError('최종 제출은 다른 도구와 분리하세요')
                    parsed=output_model.model_validate(block.input)
                    if validate:validate(parsed,consulted)
                    return parsed,consulted
                if block.name not in handlers:raise ValueError('등록되지 않은 도구')
                data=handlers[block.name](**block.input)
                consulted.append({'tool':block.name,'input':block.input})
                results.append({'type':'tool_result','tool_use_id':block.id,
                                'content':json.dumps(data,ensure_ascii=False)})
            except (ValidationError,ValueError,TypeError) as exc:
                errors=(exc.errors(include_url=False,include_context=False,include_input=False)
                        if isinstance(exc,ValidationError) else [{'msg':str(exc)}])
                last_error=errors
                trace_event('llm_client.py · tool_validation_retry',role=submit_name,attempt=attempt,errors=errors)
                results.append({'type':'tool_result','tool_use_id':block.id,'is_error':True,
                    'content':json.dumps({'errors':errors,'instruction':'허용 스키마와 오류를 확인해 수정하세요. 고객 요청을 누락하지 마세요.'},ensure_ascii=False)})
        messages.append({'role':'assistant','content':serialized})
        messages.append({'role':'user','content':results})
    raise ValueError(f'{submit_name}: 최대 응답 횟수({max_rounds}회) 내 검증 실패: {last_error}')
