"""종합 수집 결과로 고객 답변을 작성한다. API를 선택하거나 실행하지 않는다."""
import json
from execution_trace import traced
from llm_client import call_llm
from harness import read_agent


@traced('answer_writer.py · answer_payload')
def answer_payload(state,onto=None):
    return {'question':state['question'],**state['collected']}


@traced('answer_writer.py · write_answer')
def write_answer(state,onto,llm,model):
    payload=answer_payload(state)
    report_results=[r for r in payload.get('results',[]) if r.get('service')=='report' and r.get('report_available')]
    if report_results:
        # Report publication is authoritative; do not let the final LLM relabel its status.
        other_results=[r for r in payload['results'] if r.get('service')!='report']
        sections=[]
        if other_results:
            other_state={**state,'question':' / '.join(r.get('request','조회 결과') for r in other_results),
                'collected':{**state['collected'],'results':other_results,'notes':[],
                             'clarifications':[],'refusal':None}}
            sections.append(write_answer(other_state,onto,llm,model))
        labels={'ok':'리포트 생성 완료','partial':'리포트 일부 자료 부족',
                'running':'리포트 생성 중','unknown':'리포트 생성 상태 확인 필요',
                'failed':'리포트 생성 실패','not_connected':'리포트 서비스 미연결',
                'needs_input':'리포트 추가 정보 필요'}
        for result in report_results:
            publication=result.get('publication') or {}
            title=labels.get(result['status'],'리포트 처리 결과')
            if publication.get('status')=='limited':
                title+=' · 제한된 결과'
            sections.append('## '+title+'\n'+(publication.get('message') or result.get('issue') or '결과를 확인해 주세요.'))
        return '\n\n'.join(sections)
    if llm is None:
        # 오프라인 그래프 검사/계획 미리보기. main은 실제 클라이언트를 전달한다.
        return json.dumps(payload,ensure_ascii=False,default=str)
    response=call_llm(llm,model=model,max_tokens=5000,system=read_agent('answer'),
                      messages=[{'role':'user','content':json.dumps(payload,ensure_ascii=False)}])
    answer='\n'.join(block.text for block in response.content if block.type=='text').strip()
    if not answer:raise ValueError('최종 답변 모델이 텍스트를 반환하지 않았습니다')
    return answer
