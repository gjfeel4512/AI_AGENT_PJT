"""[현재 안 씀 (2026-10-13~) - AWS Bedrock Nova로 통일, finance_agent.py의 ollama 분기도 주석 처리됨]

로컬 Ollama를 Anthropic Messages API 모양(messages.create -> .content/.stop_reason)으로 감싼 어댑터.

FinancialAgent는 `llm.messages.create(...)`와 응답의 `stop_reason`/`content[].type/text/name/input/id`만 쓰므로,
이 어댑터 하나만 있으면 finance_agent.py는 그대로 재사용된다. 무료로 로컬에서 돌리려면:
  1) https://ollama.com 에서 Ollama 설치 후 실행
  2) `ollama pull qwen2.5:7b` (도구 호출 지원, 한국어 가능한 모델)
  3) .env에 LLM_PROVIDER=ollama
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

import requests

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_TIMEOUT = int(os.environ.get("OLLAMA_TIMEOUT", "600"))  # GPU 없이 CPU로만 추론하면 여러 회사/지표 질문은 오래 걸림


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
    return block if isinstance(block, dict) else {"type": block.type, "text": getattr(block, "text", ""), "name": getattr(block, "name", ""), "input": getattr(block, "input", {})}


def _to_ollama_tools(tools: list[dict]) -> list[dict]:
    return [
        {"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}}
        for t in tools
    ]


def _to_ollama_messages(system: str, messages: list[dict]) -> list[dict]:
    out = [{"role": "system", "content": system}]
    for m in messages:
        role, content = m["role"], m["content"]
        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue
        texts, tool_calls = [], []
        for raw in content:
            block = _block_as_dict(raw)
            if block["type"] == "text":
                texts.append(block["text"])
            elif block["type"] == "tool_use":
                tool_calls.append({"function": {"name": block["name"], "arguments": block["input"]}})
            elif block["type"] == "tool_result":
                out.append({"role": "tool", "content": raw["content"]})
        if texts or tool_calls:
            msg = {"role": role, "content": "\n".join(texts)}
            if tool_calls:
                msg["tool_calls"] = tool_calls
            out.append(msg)
    return out


class _MessagesAPI:
    def __init__(self, model_default: str):
        self._model_default = model_default

    def create(self, *, model: str, max_tokens: int, system: str, tools: list[dict], messages: list[dict]) -> _Response:
        payload = {
            "model": model or self._model_default,
            "messages": _to_ollama_messages(system, messages),
            "tools": _to_ollama_tools(tools),
            "stream": False,
            "options": {"num_predict": max_tokens},
        }
        resp = requests.post(f"{OLLAMA_HOST}/api/chat", json=payload, timeout=OLLAMA_TIMEOUT)
        resp.raise_for_status()
        message = resp.json()["message"]

        blocks: list[_Block] = []
        if message.get("content"):
            blocks.append(_Block(type="text", text=message["content"]))
        tool_calls = message.get("tool_calls") or []
        for i, call in enumerate(tool_calls):
            fn = call["function"]
            blocks.append(_Block(type="tool_use", name=fn["name"], input=fn.get("arguments", {}), id=f"call_{i}"))

        stop_reason = "tool_use" if tool_calls else "end_turn"
        return _Response(content=blocks, stop_reason=stop_reason)


class OllamaLLM:
    """anthropic.Anthropic()을 대체하는 로컬 무료 LLM 클라이언트."""

    def __init__(self, model: str = "qwen2.5:7b"):
        self.messages = _MessagesAPI(model)
