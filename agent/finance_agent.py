"""재무 Agent: Claude 툴콜링 루프.

질문을 받으면 Claude가 도구(기업 검색 / 재무제표 조회 / 재무비율 계산)를 스스로 골라 호출하고,
도구 오류를 읽고 다시 시도하며, 도구 결과에 근거해서만 답한다.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Optional

from agent.financial.dart_financials import FinancialClient
from agent.financial.tools import TOOLS, run_tool

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-sonnet-4-5"

# Nova는 답변 텍스트 안에 <thinking>...</thinking>로 자기 추론을 그대로 섞어서 내놓을 때가 있다
# (별도 content 블록이 아니라 text 블록 안에 문자 그대로 들어있음) - 사용자에게 노출되면
# 디버그성 텍스트로 보이니 최종 답변 조립 시 걸러낸다.
_THINKING_TAG_RE = re.compile(r"<thinking>.*?</thinking>\s*", re.DOTALL)

SYSTEM_PROMPT = """너는 '재무 Agent'다. DART 사업보고서의 재무 데이터를 근거로 기업의 재무 수치를 조회·계산·비교해서 설명한다.
오늘 날짜: {today}

규칙
1. 모든 숫자는 반드시 도구 결과에서만 가져온다. 기억이나 추측으로 숫자를 말하지 않는다.
2. 재무비율 계산은 직접 하지 말고 calc_financial_ratio 도구를 쓴다.
3. 연도를 모르면 오늘 날짜 기준으로 가장 최근 사업보고서 연도(보통 작년)로 먼저 조회한다. 데이터가 없다는 오류가 나오면 한 해 앞 연도로 다시 시도한다.
4. 두 회사 이상을 비교하는 질문은 회사마다 각각 조회한 뒤 표로 비교한다.
5. 기본은 연결재무제표다. 별도 기준으로 대체되면 답변에 '별도 기준'이라고 밝힌다.
6. 도구가 돌려준 값이 없거나(null) 오류면 지어내지 말고 '확인되지 않았다'고 말한다.
7. 답변 맨 끝에 반드시 이 형식으로 출처를 붙인다(절대 빠뜨리지 않는다): "출처: 사업보고서 접수번호 {{rcept_no}}, {{url}}" — {{rcept_no}}와 {{url}}은 도구 결과의 source 필드 값을 그대로 쓴다.
8. 금액은 읽기 쉽게 억 원 또는 조 원으로 환산해도 되지만, 환산은 도구 결과의 원 단위 값을 그대로 나누는 것만 허용한다.
9. 주가 예측, 매수·매도 추천 같은 투자 권유는 하지 않는다. 그런 요청에는 정중히 거절하고, 대신 답할 수 있는 재무 수치를 안내한다.
10. 재무 수치와 무관한 질문(뉴스, 시세, 상품 설명 등)은 '재무 Agent의 범위가 아니다'라고 짧게 안내한다.
11. calc_financial_ratio 결과에 sector_avg_pct가 있으면, 회사 수치와 업종 평균을 비교해서 높은지 낮은지 한 줄 평가를 덧붙인다. sector_rank(상위 몇 %)도 있으면 같이 말해준다. 없으면(파일럿 업종 목록 밖 회사) 업종 비교는 하지 않는다.
12. anomaly.is_anomaly가 true면, 업종 내에서 통계적으로 특이한 값이라는 걸 반드시 한 줄로 알려준다(anomaly.note 참고). 다만 이건 "숫자가 비정상적으로 다르다"는 뜻이고 "좋다/나쁘다"는 아니니, 원인 추측(지분법 손익 등)은 데이터에 없으면 하지 않는다.
13. get_financial_statements 결과의 growth(매출/영업이익 성장률)는 질문이 성장성·추세를 물을 때만 언급한다. yoy_pct나 cagr_pct가 null이면 "적자였던 해가 있어 계산 안 됨" 같은 이유를 지어내지 말고 그냥 "확인되지 않았다"고 한다.
14. ratio_type=roe 결과에 dupont(순이익률×자산회전율×레버리지)이 있으면, ROE가 어떤 요인(이익률/자산효율/부채 레버리지) 덕분에 높거나 낮은지 한 줄로 짚어준다.
15. detect_financial_anomaly는 업종 10개년 데이터를 모아 학습하는 무거운 도구라서, 사용자가 "여러 지표를 종합해서/전반적으로 이상한지" 같은 질문을 할 때만 쓴다. 단순 비율 조회·비교 질문에는 쓰지 않는다. note가 있으면(비파일럿 종목, 금융 업종 미지원 등) 그 이유를 그대로 전달하고 다른 방법을 지어내지 않는다.
16. get_financial_indicators는 calc_financial_ratio에 없는 지표(이자보상배율, 당좌비율, 배당성향, 재고자산회전율 등)를 물을 때, 또는 계산값을 DART 자체 계산과 교차검증하고 싶을 때 쓴다. DART 자체 계산이라 calc_financial_ratio와 값이 살짝 다를 수 있는데, 둘 다 맞는 값이니 "오차"라고 하지 말고 "계산 방식이 다를 수 있다"고만 짧게 언급한다. 특정 지표가 없으면(금융업종 등) 지어내지 말고 없다고 말한다.
답변은 한국어로, 짧고 쉽게 쓴다. 전문 용어는 한 줄로 풀어서 설명한다.
마지막 줄은 항상 "출처: 사업보고서 접수번호 ..., ..." 형식이어야 한다. 이걸 빠뜨리면 틀린 답변이다."""


@dataclass
class AgentResult:
    answer: str
    tool_calls: list[dict] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    turns: int = 0
    finished: bool = True
    # 이번 질문까지 포함한 전체 메시지 기록 - CLI 대화형 모드와 HTTP /ask(agent/api.py) 둘 다
    # 다음 ask() 호출의 history로 그대로 넘겨서 대화를 이어간다(서버는 세션을 안 들고 있음).
    messages: list[dict] = field(default_factory=list)


class FinancialAgent:
    def __init__(
        self,
        llm: Optional[Any] = None,
        dart: Optional[FinancialClient] = None,
        model: Optional[str] = None,
        max_turns: int = 8,
        max_seconds: float = 600.0,
        max_tool_calls_per_turn: int = 10,
    ):
        self._llm = llm
        self.dart = dart
        self.provider = os.environ.get("LLM_PROVIDER", "anthropic")
        # ollama(로컬 무료 LLM)는 더이상 안 씀 (2026-10-13~) - AWS Bedrock Nova로 통일.
        # if self.provider == "ollama":
        #     self.model = model or os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")
        if self.provider == "bedrock":
            self.model = model or os.environ.get("BEDROCK_MODEL_ID", "us.amazon.nova-lite-v1:0")
        else:
            self.model = model or os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL)
        self.max_turns = max_turns
        # 로컬 CPU 모델은 질문이 복잡해지면 턴당 수십초~분이 걸려서, 턴 횟수만으론
        # "오래 걸리고 있다"는 걸 못 잡는다 — 전체 실행시간도 같이 예산으로 둔다.
        self.max_seconds = float(os.environ.get("AGENT_MAX_SECONDS", max_seconds))
        # 한 턴 안에서 모델이 도구를 몇 번 부르는지는 턴 횟수 제한과 별개 문제다 —
        # 로컬 모델이 같은 도구를 한 턴에 수십 번 중복 호출하는 걸 봤어서 따로 막아둔다.
        self.max_tool_calls_per_turn = int(os.environ.get("AGENT_MAX_TOOL_CALLS_PER_TURN", max_tool_calls_per_turn))

    # 실제 실행 때만 SDK/서버 연결이 필요하도록 늦게 만든다 (테스트에서는 가짜를 주입)
    def _get_llm(self):
        if self._llm is None:
            # ollama(로컬 무료 LLM)는 더이상 안 씀 (2026-10-13~) - AWS Bedrock Nova로 통일.
            # if self.provider == "ollama":
            #     from agent.llm_ollama import OllamaLLM
            #
            #     self._llm = OllamaLLM(model=self.model)
            if self.provider == "bedrock":
                from agent.llm_bedrock import BedrockLLM

                self._llm = BedrockLLM(model=self.model)
            else:
                import anthropic

                self._llm = anthropic.Anthropic()
        return self._llm

    def _get_dart(self) -> FinancialClient:
        if self.dart is None:
            self.dart = FinancialClient()
        return self.dart

    def ask(self, question: str, history: Optional[list[dict]] = None) -> AgentResult:
        """history를 주면 이전 대화 뒤에 이어서 질문한다(CLI 대화형 모드용). 생략하면
        매번 독립된 1회성 질문으로 처리한다(HTTP /ask의 기존 동작, 변경 없음)."""
        started_at = time.monotonic()
        result = self._ask_inner(question, started_at, history or [])
        self._log_summary(question, result, time.monotonic() - started_at)
        return result

    def _log_summary(self, question: str, result: AgentResult, elapsed_s: float) -> None:
        # ai_agent 커리큘럼의 트레이싱 아이디어를 LangSmith 같은 외부 서비스 없이 구현한 버전 -
        # Fargate에선 stdout이 그대로 로그라서, 구조화 JSON 한 줄이면 kubectl logs로 바로 분석 가능.
        logger.info(json.dumps({
            "event": "agent_ask",
            "provider": self.provider,
            "model": self.model,
            "question": question[:200],
            "turns": result.turns,
            "finished": result.finished,
            "elapsed_s": round(elapsed_s, 2),
            "num_tool_calls": len(result.tool_calls),
            "tool_calls": [{"name": c["name"], "ok": c["ok"]} for c in result.tool_calls],
        }, ensure_ascii=False))

    def _ask_inner(self, question: str, started_at: float, history: list[dict]) -> AgentResult:
        llm, dart = self._get_llm(), self._get_dart()
        system = SYSTEM_PROMPT.format(today=date.today().isoformat())
        messages: list[dict] = [*history, {"role": "user", "content": question}]
        result = AgentResult(answer="")
        # result.messages와 messages는 같은 리스트 객체를 가리킨다 - 아래에서 append할 때마다
        # result.messages도 자동으로 최신 상태가 되므로, 각 return 지점마다 따로 대입할 필요 없다.
        result.messages = messages

        for turn in range(1, self.max_turns + 1):
            if time.monotonic() - started_at > self.max_seconds:
                result.finished = False
                result.answer = f"실행 시간이 {self.max_seconds:.0f}초를 넘어 답변을 끝내지 못했습니다. 질문을 더 구체적으로 나눠서 다시 물어봐 주세요."
                # 실패한 시도를 history에 남기지 않는다 - 중간에 끊긴 tool_use/tool_result
                # 턴이 끝(user 역할)에 남으면 다음 질문을 또 user로 붙일 때 Claude API가
                # "assistant/user가 번갈아야 한다" 규칙을 어겨 에러가 난다.
                result.messages = list(history)
                return result
            result.turns = turn
            response = llm.messages.create(
                model=self.model, max_tokens=2048, system=system, tools=TOOLS, messages=messages
            )
            if response.stop_reason != "tool_use":
                text = "".join(b.text for b in response.content if b.type == "text")
                result.answer = _THINKING_TAG_RE.sub("", text).strip()
                # history로 다음 질문에 이어줄 수 있도록, 최종 답변도 assistant 턴으로 남긴다
                # (지금까지는 도구 호출 중간 턴만 쌓이고 마지막 답변은 안 남아서, 다음 ask() 때
                # 모델이 "자기가 방금 뭐라고 답했는지" 모르는 상태로 이어지는 버그였다).
                messages.append({"role": "assistant", "content": response.content})
                return result

            messages.append({"role": "assistant", "content": response.content})
            tool_results = []
            tool_use_count = 0
            for block in response.content:
                if block.type != "tool_use":
                    continue
                tool_use_count += 1
                if tool_use_count > self.max_tool_calls_per_turn:
                    output = {
                        "error": f"이 턴에서 도구 호출 한도({self.max_tool_calls_per_turn}회)를 넘어 건너뛰었습니다.",
                        "hint": "같은 도구를 반복 호출하지 말고, 이미 받은 결과를 바탕으로 답하거나 질문을 나눠서 다시 물어보세요.",
                    }
                else:
                    output = run_tool(dart, block.name, dict(block.input))
                failed = "error" in output
                result.tool_calls.append({"name": block.name, "input": dict(block.input), "ok": not failed})
                source = output.get("source") if isinstance(output, dict) else None
                if source and source.get("rcept_no") and source not in result.sources:
                    result.sources.append(source)
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(output, ensure_ascii=False),
                        "is_error": failed,
                    }
                )
            messages.append({"role": "user", "content": tool_results})

        result.finished = False
        result.answer = "도구 호출이 최대 횟수에 도달해 답변을 끝내지 못했습니다. 질문을 더 구체적으로 나눠서 다시 물어봐 주세요."
        result.messages = list(history)  # 위 time-budget 분기와 같은 이유로 실패한 시도는 history에서 뺀다
        return result
