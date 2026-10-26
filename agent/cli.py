"""사용법 (저장소 루트에서):
  1회성 질문:    python -m agent.cli "삼성전자와 SK하이닉스의 최근 3개년 영업이익률을 비교해줘" -v
  대화형(이어지는 질문): python -m agent.cli
"""
from __future__ import annotations

import argparse
import json
import logging

from agent.env import load_env
from agent.finance_agent import FinancialAgent


def _print_result(result, verbose: bool) -> None:
    print(result.answer)
    if verbose:
        print("\n--- 도구 호출 ---")
        for call in result.tool_calls:
            print(("OK  " if call["ok"] else "ERR ") + call["name"], json.dumps(call["input"], ensure_ascii=False))
        print(f"(턴 {result.turns}, 완료={result.finished})")


def _repl(agent: FinancialAgent, verbose: bool) -> None:
    print("재무 Agent 대화형 모드 - 종료: exit/quit, 대화 초기화: new")
    history: list[dict] = []
    while True:
        try:
            question = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not question:
            continue
        if question in ("exit", "quit"):
            break
        if question == "new":
            history = []
            print("(대화 기록을 초기화했습니다)")
            continue
        result = agent.ask(question, history=history)
        _print_result(result, verbose)
        history = result.messages  # 대화가 길어질수록 다음 질문의 LLM 호출 토큰도 늘어난다 - 길어지면 new로 초기화


def main() -> None:
    parser = argparse.ArgumentParser(description="재무 Agent")
    parser.add_argument("question", nargs="?", help="재무 관련 질문 (생략하면 대화형 모드)")
    parser.add_argument("-v", "--verbose", action="store_true", help="도구 호출 기록도 출력")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")  # finance_agent의 구조화 로그가 stdout(->kubectl logs)에 보이게
    load_env()
    agent = FinancialAgent()

    if args.question:
        _print_result(agent.ask(args.question), args.verbose)
    else:
        _repl(agent, args.verbose)


if __name__ == "__main__":
    main()
