"""실행: python llm_demo.py '삼성전자와 SK하이닉스 현재가 알려줘'

Anthropic API 직접 호출. ANTHROPIC_API_KEY 설정 필요. 기본 모델: claude-haiku-5-5.
LangGraph로 요청을 담당 노드에 배정한다. 현재 활성 담당은 KIS뿐이며 API·후처리 준비 명세를 반환한다.
"""
import argparse
import json
import os
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from ontology import load
from workflow import build_graph
from relations import format_routes
from execution_trace import ExecutionTrace, traced, trace_event


def main():
    root = Path(__file__).resolve().parent
    # 실행한 터미널의 폴더가 아니라 이 파일 위치를 기준으로 sample/.env를 읽는다.
    # override=False: 셸/배포 환경에서 이미 지정한 값은 .env로 덮어쓰지 않는다.
    load_dotenv(root.parent / '.env', override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    # 실행 인자를 주면 그대로 사용하고, VS Code 등에서 인자 없이 실행하면 직접 입력받는다.
    parser.add_argument('question', nargs='?', help='생략하면 터미널에서 질문 입력')
    parser.add_argument('--model', default=os.getenv('ANTHROPIC_MODEL', 'claude-haiku-5-5'))
    parser.add_argument('--trace-dir', type=Path, default=root / 'traces', help='입출력 추적 JSONL 저장 폴더')
    args = parser.parse_args()
    if args.question is None:
        try:
            args.question = input('질문을 입력하세요: ').strip()
        except (EOFError, KeyboardInterrupt):
            parser.exit(message='\n질문 입력을 취소했습니다.\n')
    if not args.question.strip():
        parser.error('질문을 입력해주세요.')
    if not os.getenv('ANTHROPIC_API_KEY'):
        parser.error('sample/.env 또는 환경변수에 ANTHROPIC_API_KEY를 설정하세요.')
    with ExecutionTrace(args.trace_dir) as trace:
        print(f"실행 추적 파일: {trace.path}", flush=True)
        trace_event('llm_demo.py · 입력', question=args.question, model=args.model)
        run_question(root, args.question, args.model)


@traced("llm_demo.py · run_question")
def run_question(root, question, model):
    from anthropic import Anthropic
    onto = load(root)
    today = datetime.now(ZoneInfo('Asia/Seoul')).date()
    with Anthropic() as llm:
        graph = build_graph(onto, llm, model, today=today)
        state = graph.invoke({'question': question}, config={'recursion_limit': 200})
    plan = state['plan']
    print('== LLM이 생성하고 코드로 검증한 요청별 계획 ==')
    print(plan.model_dump_json(indent=2))
    print('== 요청별 ontology 관계 검색: Agent/API 후보 경로 ==')
    print(format_routes(state['relation_routes']))
    print('== 담당별 결과: status로 실제 조회 여부를 확인하세요 ==')
    results = list(state['results'].values())
    print(json.dumps(results, ensure_ascii=False, indent=2))
    print('== 종합 응답 ==')
    print(state['answer'])
    trace_event('llm_demo.py · 완료', status='held' if state['blocked'] else 'finished', results=results)
    if plan.refusal or plan.clarifications:
        print('거절 또는 추가 확인이 필요하여 Agent 전달을 보류했습니다.')


if __name__ == '__main__':
    main()
