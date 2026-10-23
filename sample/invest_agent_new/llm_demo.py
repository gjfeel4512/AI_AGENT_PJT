"""실행: python main.py '삼성전자와 SK하이닉스 현재가 알려줘'

LLM은 재무 Agent(필감중님 팀)와 동일하게 AWS Bedrock을 쓴다(llm_bedrock.py) - 별도
Anthropic API 키가 필요 없고, 환경에 이미 있는 AWS 자격증명을 그대로 쓴다. 기본 모델:
us.anthropic.claude-haiku-5-5(크로스리전 추론 프로필).
LangGraph로 요청을 담당 노드에 배정한다. 현재 활성 담당은 KIS·재무뿐이다. 기본으로 spot·history GET 조회를 실행하며 --plan-only로 계획만 확인할 수 있다.
"""
import argparse
import json
import os
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv

from ontology import load
from workflow import build_graph
from report_client import make_report_executor
from relations import format_routes
from master.bootstrap import initialize_masters
from master.auth_kis import KisAuth
from quote_executor import execute_quote
from execution_trace import ExecutionTrace, traced, trace_event, encode
from market_clock import parse_market_time
from history_executor import execute_history

# 재무 Agent(필감중님 팀)의 /ask HTTP 엔드포인트. 포트는 agent/api.py 기준(main 브랜치는
# 8010, 이 브랜치가 머지되기 전 로컬 테스트 중이면 agent/api.py가 실제로 뜬 포트로 맞출 것.
FINANCE_TEAM_AGENT_URL = os.getenv('FINANCE_TEAM_AGENT_URL', 'http://localhost:8010')


def ask_financial_agent(task, prior_turns):
    """ServiceTask.question(자연어)을 그대로 /ask에 넘긴다 - 재무제표 숫자뿐 아니라
    비율(부채비율 등) 계산도 재무 Agent의 tool-calling이 처리하므로 /financials(숫자 전용)
    대신 /ask를 쓴다. prior_turns({question,answer} 쌍)는 재무 Agent가 받는 Anthropic
    메시지 블록 모양({role,content})으로 변환해서 같이 보낸다 - 대화 연속성용."""
    history = []
    for turn in prior_turns:
        history.append({'role': 'user', 'content': turn['question']})
        history.append({'role': 'assistant', 'content': turn['answer']})
    response = requests.post(f'{FINANCE_TEAM_AGENT_URL}/ask',
                             # 재무 Agent 프로세스가 막 뜬 직후 첫 요청은 90초 가까이
                             # 걸릴 수 있다(실측 88초) - 이후엔 캐시돼서 몇 초로 줄어든다.
                             json={'question': task.question, 'history': history}, timeout=120)
    response.raise_for_status()
    return response.json()['answer']


# 보고서 Agent(세호님 팀)의 /integration/reports. api.py와 동일하게
# report_client.make_report_executor로 연결한다(종목코드·기준일은 ontology에서 직접 파싱).
REPORT_AGENT_URL = os.getenv('REPORT_AGENT_URL')
REPORT_AGENT_WRITER = os.getenv('REPORT_AGENT_WRITER', 'template')


def main():
    root = Path(__file__).resolve().parent
    # 실행한 터미널의 폴더가 아니라 이 파일 위치를 기준으로 sample/.env를 읽는다.
    # override=False: 셸/배포 환경에서 이미 지정한 값은 .env로 덮어쓰지 않는다.
    load_dotenv(root.parent / '.env', override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    # 실행 인자를 주면 그대로 사용하고, VS Code 등에서 인자 없이 실행하면 직접 입력받는다.
    parser.add_argument('question', nargs='?', help='생략하면 터미널에서 질문 입력')
    parser.add_argument('--model', default=os.getenv('BEDROCK_MODEL_ID', 'us.anthropic.claude-haiku-5-5'))
    parser.add_argument('--trace-dir', type=Path, default=root / 'traces', help='입출력 추적 JSONL 저장 폴더')
    execution = parser.add_mutually_exclusive_group()
    execution.add_argument('--execute-quotes', dest='execute_quotes', action='store_true', help='spot·history 시세 GET 조회 실행 (기본값, 기존 명령 호환)')
    execution.add_argument('--plan-only', dest='execute_quotes', action='store_false', help='고객 시세 API는 호출하지 않고 계획만 확인 (시작 데이터 갱신은 수행)')
    parser.set_defaults(execute_quotes=True)
    parser.add_argument('--initialize-only', action='store_true', help='시작 데이터 준비(유효하면 재사용) 후 종료')
    parser.add_argument('--refresh-masters', action='store_true', help='07:10 갱신 여부와 관계없이 세 마스터 강제 갱신')
    parser.add_argument('--market-time', help='시간대 테스트 HH:MM 또는 pass. 생략하면 질문 다음에 입력')
    args = parser.parse_args()
    with ExecutionTrace(args.trace_dir) as trace:
        print(f"실행 추적 파일: {trace.path}", flush=True)
        # 고객 질문 전에 07:10 갱신 구간을 확인한다. 유효하면 재사용하고 갱신 실패 시 중단한다.
        try:
            auth = KisAuth.from_env()
            startup = initialize_masters(root, auth=auth, force=args.refresh_masters)
        except (ValueError, RuntimeError, OSError) as exc:
            parser.exit(1, f'시작 데이터 준비 실패: {exc}\n')
        if args.initialize_only:
            return
        if args.question is None:
            try:
                args.question = input('질문을 입력하세요: ').strip()
            except (EOFError, KeyboardInterrupt):
                parser.exit(message='\n질문 입력을 취소했습니다.\n')
        if not args.question.strip():
            parser.error('질문을 입력해주세요.')
        while True:
            try:
                raw_time = args.market_time if args.market_time is not None else input('market_time을 입력하세요 : ')
                market_time = parse_market_time(raw_time)
                break
            except ValueError as exc:
                if args.market_time is not None:
                    parser.error(str(exc))
                print(exc)
            except (EOFError, KeyboardInterrupt):
                parser.exit(message='\n시간 입력을 취소했습니다.\n')
        trace_event('llm_demo.py · 입력', question=args.question, model=args.model, market_time=market_time,
                    clock_source='test_input' if market_time else 'system')
        run_question(root, args.question, args.model, startup=startup, auth=auth,
                     execute_quotes=args.execute_quotes, market_time=market_time)


@traced("llm_demo.py · run_question")
def run_question(root, question, model, *, startup=None, auth=None, execute_quotes=True, market_time=None,
                 prior_turns=None):
    from llm_bedrock import BedrockLLM
    if startup is None:
        auth = auth or KisAuth.from_env()
        startup = initialize_masters(root, auth=auth)
    trace_event('llm_demo.py · 시작 데이터', summary=startup)
    onto = load(root)
    today = (market_time or datetime.now(ZoneInfo('Asia/Seoul'))).date()
    with BedrockLLM(model) as llm:
        if execute_quotes and auth is None:
            raise ValueError('시세 실행에 사용할 시작 인증 객체가 없습니다')
        runner = (lambda task, prepared: execute_quote(task, onto, prepared, auth=auth)) if execute_quotes else None
        history_runner = (lambda task, prepared: execute_history(task,onto,prepared,auth=auth)) if execute_quotes else None
        graph = build_graph(onto, llm, model, today=today, quote_executor=runner,
                            history_executor=history_runner, financial_executor=ask_financial_agent,
                            report_executor=make_report_executor(REPORT_AGENT_URL, onto, today,
                                                                 writer=REPORT_AGENT_WRITER),
                            market_time=market_time, models={
                                'router':os.getenv('BEDROCK_ROUTER_MODEL_ID',model),
                                'api_analyzer':os.getenv('BEDROCK_API_MODEL_ID',model),
                                'answer':os.getenv('BEDROCK_ANSWER_MODEL_ID',model)})
        state = graph.invoke({'question': question, 'prior_turns': prior_turns or []},
                             config={'recursion_limit': 200})
    plan = state['plan']
    print('== 종합 분류: 담당별 작업 계획 ==')
    print(plan.model_dump_json(indent=2))
    print('== 요청별 ontology 관계 검색: Agent/API 후보 경로 ==')
    print(format_routes(state['relation_routes']))
    print('== 담당별 결과: status로 실제 조회 여부를 확인하세요 ==')
    results = list(state['results'].values())
    print(json.dumps(encode(results), ensure_ascii=False, indent=2))
    print('== 종합 응답 ==')
    print(state['answer'])
    trace_event('llm_demo.py · 완료', status='held' if state['blocked'] else 'finished', results=results)
    if plan.refusal:
        print('요청이 거절되어 담당 실행을 보류했습니다.')


if __name__ == '__main__':
    main()
