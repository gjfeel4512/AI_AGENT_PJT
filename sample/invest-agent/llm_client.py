"""종합·KIS 노드가 공유하는 LLM 호출과 추적."""
from execution_trace import traced


@traced("llm_client.py · call_llm / Anthropic messages.create")
def call_llm(llm, **request):
    """모델에 실제 전달한 프롬프트·스키마와 응답을 기록한다. SDK 클라이언트는 기록하지 않는다."""
    return llm.messages.create(**request)
