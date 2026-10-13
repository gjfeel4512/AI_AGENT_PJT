"""agent/llm_bedrock.py의 Anthropic<->Converse API 변환 로직만 검증 (실제 AWS 호출 없음)."""
from types import SimpleNamespace

from agent.llm_bedrock import _Block, _to_converse_messages, _to_converse_tools, _MessagesAPI


def test_to_converse_tools_wraps_name_description_schema():
    tools = [{"name": "search_company", "description": "검색", "input_schema": {"type": "object", "properties": {}}}]
    assert _to_converse_tools(tools) == {
        "tools": [{"toolSpec": {"name": "search_company", "description": "검색", "inputSchema": {"json": tools[0]["input_schema"]}}}]
    }


def test_to_converse_messages_translates_tool_use_and_tool_result():
    messages = [
        {"role": "user", "content": "삼성전자 매출은?"},
        {"role": "assistant", "content": [SimpleNamespace(type="tool_use", name="search_company", input={"query": "삼성전자"}, id="t1", text="")]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "{}", "is_error": False}]},
    ]
    out = _to_converse_messages(messages)
    assert out[0] == {"role": "user", "content": [{"text": "삼성전자 매출은?"}]}
    assert out[1] == {"role": "assistant", "content": [{"toolUse": {"toolUseId": "t1", "name": "search_company", "input": {"query": "삼성전자"}}}]}
    assert out[2] == {"role": "user", "content": [{"toolResult": {"toolUseId": "t1", "content": [{"text": "{}"}], "status": "success"}}]}


def test_to_converse_messages_marks_failed_tool_result_as_error_status():
    messages = [{"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "{\"error\":\"x\"}", "is_error": True}]}]
    out = _to_converse_messages(messages)
    assert out[0]["content"][0]["toolResult"]["status"] == "error"


class _FakeBedrockClient:
    def __init__(self, response):
        self._response = response

    def converse(self, **kwargs):
        return self._response


def test_messages_api_parses_text_and_tool_use_blocks():
    fake_response = {
        "output": {"message": {"role": "assistant", "content": [
            {"text": "확인해볼게요"},
            {"toolUse": {"toolUseId": "t1", "name": "search_company", "input": {"query": "삼성전자"}}},
        ]}},
        "stopReason": "tool_use",
    }
    api = _MessagesAPI("us.amazon.nova-lite-v1:0", _FakeBedrockClient(fake_response))
    result = api.create(model="", max_tokens=100, system="sys", tools=[], messages=[{"role": "user", "content": "q"}])

    assert result.stop_reason == "tool_use"
    assert result.content == [
        _Block(type="text", text="확인해볼게요"),
        _Block(type="tool_use", name="search_company", input={"query": "삼성전자"}, id="t1"),
    ]


if __name__ == "__main__":
    test_to_converse_tools_wraps_name_description_schema()
    test_to_converse_messages_translates_tool_use_and_tool_result()
    test_to_converse_messages_marks_failed_tool_result_as_error_status()
    test_messages_api_parses_text_and_tool_use_blocks()
    print("ok")
