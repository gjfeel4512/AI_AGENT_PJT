"""evals/financial_questions.json 질문들을 실제 FinancialAgent(DART+Bedrock 실호출)로 돌려서
결과를 엑셀로 정리하는 1회성 테스트 스크립트. 질문당 수십 초~분 걸린다(실제 API 호출).

기존 평가 세트(10개, 비율/비교/별칭/미존재기업/투자권유 거절/범위밖 질문)에 2026-10-14에 추가한
기능(성장률/듀폰분해/다변량 이상치/비상장사 조회) 검증용 4개를 더해서 총 14개를 돌린다.

사용법 (저장소 루트에서): python -m scripts.run_eval_to_excel
pandas/openpyxl 필요 - 이미 로컬에 설치돼 있음(requirements-agent.txt엔 안 넣음, Agent 런타임이
아니라 평가용 1회성 스크립트라 컨테이너에 들어갈 필요 없음).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd

from agent.env import load_env
from agent.finance_agent import FinancialAgent

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS_FILE = ROOT / "evals" / "financial_questions.json"
OUTPUT_FILE = ROOT / "evals" / "agent_eval_results.xlsx"

EXTRA_QUESTIONS = [
    {"id": "F11", "type": "roe_dupont", "question": "SK하이닉스의 ROE를 분석해줘"},
    {"id": "F12", "type": "growth", "question": "삼성전자 최근 매출 성장세 알려줘"},
    {"id": "F13", "type": "multivariate_anomaly", "question": "삼성전자가 업종 내에서 전반적으로 이상한 점이 있는지 알려줘"},
    {"id": "F14", "type": "unlisted_company", "question": "비바리퍼블리카의 영업이익률 알려줘"},
]


def run_one(agent: FinancialAgent, question: str) -> dict:
    started = time.monotonic()
    try:
        result = agent.ask(question)
        return {
            "answer": result.answer,
            "tool_calls": ", ".join(f"{c['name']}({'OK' if c['ok'] else 'FAIL'})" for c in result.tool_calls),
            "turns": result.turns,
            "finished": result.finished,
            "elapsed_s": round(time.monotonic() - started, 2),
            "error": "",
        }
    except Exception as exc:
        return {
            "answer": "", "tool_calls": "", "turns": None, "finished": False,
            "elapsed_s": round(time.monotonic() - started, 2), "error": f"{type(exc).__name__}: {exc}",
        }


def main() -> None:
    load_env()
    questions = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8")) + EXTRA_QUESTIONS
    agent = FinancialAgent()

    rows = []
    for q in questions:
        print(f"[{q['id']}] {q['question']} ...", flush=True)
        outcome = run_one(agent, q["question"])
        rows.append({"id": q["id"], "type": q.get("type", ""), "question": q["question"], **outcome})
        print(f"  -> {outcome['elapsed_s']}s, turns={outcome['turns']}, finished={outcome['finished']}", flush=True)

    df = pd.DataFrame(rows)
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    df.to_excel(OUTPUT_FILE, index=False, sheet_name="agent_eval")
    print(f"\n결과 저장: {OUTPUT_FILE} ({len(rows)}개 질문)")


if __name__ == "__main__":
    main()
