"""Bedrock Converse API를 Anthropic Messages API 모양(messages.create -> .content/.stop_reason)으로 감싼 어댑터.

Converse API는 Bedrock에 올라간 모델이면 어떤 공급사든(Amazon Nova, Anthropic Claude 등) 같은
요청/응답 모양(system/messages/toolConfig, output.message/stopReason)을 쓰므로, 이 어댑터는
모델 공급사와 무관하게 동작한다 - 실제로 Nova와 Claude 둘 다 같은 코드로 호출해서 확인함.

2026-10-13엔 Claude가 이 계정 공유 IAM 정책의 aws-marketplace:* 누락으로 막혀있다고 보고
Nova로 전환했는데, 2026-10-14에 agent-service IAM 역할로 직접 재검증해보니 틀린 진단이었음
- 그 역할 정책에 Claude ARN을 애초에 안 넣었던 것뿐. 지금은 Claude로 전환(terraform/envs/dev).

사용법: .env에 LLM_PROVIDER=bedrock, BEDROCK_MODEL_ID=<크로스리전 추론 프로필 ID>
(on-demand invocation은 지원 안 해서 us./global. 접두사 프로필 ID를 써야 함,
예: us.anthropic.claude-haiku-4-5-20251001-v1:0), BEDROCK_REGION=us-west-1.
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

    def create(self, *, model: str, max_tokens: int, system: str, tools: list[dict], messages: list[dict]) -> _Response:
        response = self._client.converse(
            modelId=model or self._model_default,
            system=[{"text": system}],
            messages=_to_converse_messages(messages),
            toolConfig=_to_converse_tools(tools),
            inferenceConfig={"maxTokens": max_tokens},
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
    """anthropic.Anthropic()을 대체하는 Bedrock Converse API 클라이언트 (Nova Lite/Pro 전용)."""

    def __init__(self, model: str = "us.amazon.nova-lite-v1:0", region: str = BEDROCK_REGION):
        client = boto3.client("bedrock-runtime", region_name=region)
        self.messages = _MessagesAPI(model, client)
