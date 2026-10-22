"""anthropic.Anthropic()을 대체하는 Bedrock Converse API 어댑터.

agent/llm_bedrock.py(재무 Agent)와 같은 어댑터를 여기 따로 둔다 - import로 재무 Agent
코드를 끌어오면 옵션 C(프로세스 독립 유지)가 깨지므로, 작고 공급사 무관한 이 어댑터는
각 서비스가 자기 것을 들고 있는 쪽이 맞다. 팀이 이미 돈 내고 쓰는 AWS Bedrock 자격증명을
재사용하므로, Supervisor만 따로 Anthropic API 키를 발급받을 필요가 없다.

사용법: .env에 LLM_PROVIDER 불필요(항상 Bedrock) - BEDROCK_MODEL_ID(크로스리전 추론
프로필, 예: us.anthropic.claude-haiku-5-5), BEDROCK_REGION=us-west-1(기본값).
AWS 자격증명은 재무 Agent와 동일하게 환경의 AWS 자격증명(예: ~/.aws/credentials,
IRSA)을 그대로 쓴다 - 이 모듈에서 따로 안 읽음.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

import boto3

BEDROCK_REGION = os.environ.get("BEDROCK_REGION", "us-west-1")


@dataclass
class _Block:
    type: str
    text: str = ""
    name: str = ""
    input: dict = field(default_factory=dict)
    id: str = ""


@dataclass
class _Response:
    content: list[_Block]
    stop_reason: str


def _block_as_dict(block: Any) -> dict:
    return block if isinstance(block, dict) else {"type": block.type, "text": getattr(block, "text", ""), "name": getattr(block, "name", ""), "input": getattr(block, "input", {}), "id": getattr(block, "id", "")}


def _to_converse_tools(tools: list[dict]) -> dict:
    return {"tools": [{"toolSpec": {"name": t["name"], "description": t["description"], "inputSchema": {"json": t["input_schema"]}}} for t in tools]}


def _to_converse_messages(messages: list[dict]) -> list[dict]:
    out = []
    for m in messages:
        role, content = m["role"], m["content"]
        if isinstance(content, str):
            out.append({"role": role, "content": [{"text": content}]})
            continue
        parts = []
        for raw in content:
            if isinstance(raw, dict) and raw.get("type") == "tool_result":
                parts.append({
                    "toolResult": {
                        "toolUseId": raw["tool_use_id"],
                        "content": [{"text": raw["content"]}],
                        "status": "error" if raw.get("is_error") else "success",
                    }
                })
                continue
            block = _block_as_dict(raw)
            if block["type"] == "text":
                parts.append({"text": block["text"]})
            elif block["type"] == "tool_use":
                parts.append({"toolUse": {"toolUseId": block["id"], "name": block["name"], "input": block["input"]}})
        out.append({"role": role, "content": parts})
    return out


class _MessagesAPI:
    def __init__(self, model_default: str, client):
        self._model_default = model_default
        self._client = client

    def create(self, *, model: str, max_tokens: int, system: str, messages: list[dict],
              tools: list[dict] | None = None) -> _Response:
        # answer_writer.py의 최종 답변 단계는 tool-calling이 필요 없어 tools를 안 넘긴다
        # (anthropic.Anthropic()은 생략 가능) - Bedrock Converse는 toolConfig에 빈
        # tools 리스트를 주면 거부하므로, 없을 때는 toolConfig 자체를 안 보낸다.
        kwargs = {"toolConfig": _to_converse_tools(tools)} if tools else {}
        response = self._client.converse(
            modelId=model or self._model_default,
            system=[{"text": system}],
            messages=_to_converse_messages(messages),
            inferenceConfig={"maxTokens": max_tokens},
            **kwargs,
        )
        blocks: list[_Block] = []
        for block in response["output"]["message"]["content"]:
            if "text" in block:
                blocks.append(_Block(type="text", text=block["text"]))
            elif "toolUse" in block:
                tu = block["toolUse"]
                blocks.append(_Block(type="tool_use", name=tu["name"], input=tu.get("input", {}), id=tu["toolUseId"]))

        stop_reason = "tool_use" if response["stopReason"] == "tool_use" else "end_turn"
        return _Response(content=blocks, stop_reason=stop_reason)


class BedrockLLM:
    def __init__(self, model: str, region: str = BEDROCK_REGION):
        client = boto3.client("bedrock-runtime", region_name=region)
        self.messages = _MessagesAPI(model, client)

    # anthropic.Anthropic()과 자리를 바꿔 끼울 수 있게 with문도 그냥 통과시킨다
    # (boto3 클라이언트는 명시적으로 닫을 필요가 없음).
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False
