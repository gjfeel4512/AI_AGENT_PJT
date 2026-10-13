"""사용법 (저장소 루트에서):  python -m agent.cli "삼성전자와 SK하이닉스의 최근 3개년 영업이익률을 비교해줘" -v"""
from __future__ import annotations

import argparse
import json
import logging

from agent.env import load_env
from agent.finance_agent import FinancialAgent


def main() -> None:
    parser = argparse.ArgumentParser(description="재무 Agent")
    parser.add_argument("question", help="재무 관련 질문")
    parser.add_argument("-v", "--verbose", action="store_true", help="도구 호출 기록도 출력")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")  # finance_agent의 구조화 로그가 stdout(->kubectl logs)에 보이게
    load_env()
    result = FinancialAgent().ask(args.question)
    print(result.answer)
    if args.verbose:
        print("\n--- 도구 호출 ---")
        for call in result.tool_calls:
            print(("OK  " if call["ok"] else "ERR ") + call["name"], json.dumps(call["input"], ensure_ascii=False))
        print(f"(턴 {result.turns}, 완료={result.finished})")


if __name__ == "__main__":
    main()
