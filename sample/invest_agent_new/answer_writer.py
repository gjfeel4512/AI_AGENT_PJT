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
    if llm is None:
        # 오프라인 그래프 검사/계획 미리보기. main은 실제 클라이언트를 전달한다.
        return json.dumps(payload,ensure_ascii=False,default=str)
    response=call_llm(llm,model=model,max_tokens=5000,system=read_agent('answer'),
                      messages=[{'role':'user','content':json.dumps(payload,ensure_ascii=False)}])
    answer='\n'.join(block.text for block in response.content if block.type=='text').strip()
    if not answer:raise ValueError('최종 답변 모델이 텍스트를 반환하지 않았습니다')
    return answer
