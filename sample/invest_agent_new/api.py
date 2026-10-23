"""태원님 Supervisor를 HTTP로 노출한다 - 화면(frontend)이 /ask 한 곳에서 시세/재무/보고서
질문을 전부 보내고, 실제 라우팅은 workflow.py의 Supervisor가 결정한다. 재무·보고서 Agent는
독립된 프로세스/포트로 띄우고 HTTP로만 호출한다(같은 파드에 흡수하지 않음).

실행: cd sample/invest_agent_new && python -m uvicorn api:app --host 0.0.0.0 --port 8020
사전 준비: sample/.env에 APP_KEY_REAL/APP_SECRET_REAL(KIS)만 필요 - LLM은 AWS Bedrock을
쓰므로(llm_bedrock.py) ANTHROPIC_API_KEY는 불필요. AWS 자격증명은 환경에 이미 있는 것을 그대로 씀.
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import requests
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ontology import load
from workflow import build_graph
from report_client import make_report_executor
from index_quotes import fetch_all_indices
from datetime import datetime, timedelta, timezone, date
from master.bootstrap import initialize_masters
from master.auth_kis import KisAuth
from quote_executor import execute_quote
from history_executor import execute_history
from llm_bedrock import BedrockLLM

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT.parent / ".env", override=False)  # sample/.env - llm_demo.py와 동일 위치

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)

# 재무 Agent(필감중님 팀)의 /ask. financial_execute()가 이 함수를 통해 실제로 호출한다.
FINANCE_TEAM_AGENT_URL = os.getenv("FINANCE_TEAM_AGENT_URL", "http://localhost:8010")


def ask_financial_agent(task, prior_turns: list[dict]) -> str | dict:
    # 재무 Agent의 /ask는 history를 Anthropic 메시지 블록 모양({role, content})으로 받는다
    # - Supervisor가 들고 다니는 단순 {question, answer} 쌍에서 매번 새로 구성한다.
    history = []
    for turn in prior_turns:
        history.append({"role": "user", "content": turn["question"]})
        history.append({"role": "assistant", "content": turn["answer"]})
    response = requests.post(f"{FINANCE_TEAM_AGENT_URL}/ask",
                             json={"question": task.question, "history": history},
                             timeout=120)  # 첫 요청은 DART corp_code 인덱스 로드로 느릴 수 있음(실측 88초)
    response.raise_for_status()
    data = response.json()
    if isinstance(data.get('report_input'), dict):  # report 담당이 쓸 구조화 수치가 있으면 같이 넘김
        return {'status': 'ok', 'answer': data.get('answer', ''), 'report_input': data['report_input']}
    return data['answer']


# KIS 인증/마스터데이터/ontology 초기화는 무거우니 import 시점이 아니라 서버가 뜰 때(lifespan)만 실행
_state: dict = {"onto": None, "auth": None}
_model = os.getenv("BEDROCK_MODEL_ID", "us.anthropic.claude-haiku-5-5")  # 크로스리전 추론 프로필 ID (us./global. 접두사 필요)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["auth"] = KisAuth.from_env()
    initialize_masters(ROOT, auth=_state["auth"])
    _state["onto"] = load(ROOT)
    yield


app = FastAPI(title="투자 Supervisor API", lifespan=lifespan)
# 기본값은 전부 차단 - 화면 도메인이 정해지면 ALLOWED_ORIGINS="https://foo.com"로 설정.
_allowed_origins = [o for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o]
app.add_middleware(
    CORSMiddleware, allow_origins=_allowed_origins, allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class ReportContext(BaseModel):
    company: str = Field(pattern=r'^\d{6}$')
    as_of: date | None = None


class AskRequest(BaseModel):
    question: str = Field(max_length=2000)  # LLM 토큰 비용 증폭 방지
    # 이전 턴의 AskResponse.messages를 그대로 돌려보내면 대화가 이어진다(생략하면 새 대화)
    history: list[dict] = Field(default_factory=list, max_length=20)
    request_id: str | None = Field(default=None, pattern=r'^[A-Za-z0-9_-]{8,100}$')
    report_context: ReportContext | None = None


class AskResponse(BaseModel):
    answer: str
    reports: list[dict] = Field(default_factory=list)
    sources: list[dict] = Field(default_factory=list)
    finished: bool = True
    messages: list[dict] = Field(default_factory=list)  # 다음 질문의 history로 그대로 돌려보낼 전체 턴 기록


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/indices")
def indices() -> dict:
    # 메인 화면 캐러셀용 - 자연어 질문 라우팅을 거치지 않는 고정 조회라 /ask와 별도 경로.
    return {"indices": fetch_all_indices(auth=_state["auth"])}


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest) -> AskResponse:
    onto, auth = _state["onto"], _state["auth"]
    try:
        with BedrockLLM(_model) as llm:
            quote_runner = lambda task, prepared: execute_quote(task, onto, prepared, auth=auth)
            history_runner = lambda task, prepared: execute_history(task, onto, prepared, auth=auth)
            graph = build_graph(
                onto, llm, _model, quote_executor=quote_runner, history_executor=history_runner,
                financial_executor=ask_financial_agent,
                report_executor=make_report_executor(os.getenv('REPORT_AGENT_URL'),onto,
                    datetime.now(timezone(timedelta(hours=9))).date(),
                    writer=os.getenv('REPORT_AGENT_WRITER','template')),
                models={"router": os.getenv("BEDROCK_ROUTER_MODEL_ID", _model),
                        "api_analyzer": os.getenv("BEDROCK_API_MODEL_ID", _model),
                        "answer": os.getenv("BEDROCK_ANSWER_MODEL_ID", _model)},
            )
            state = graph.invoke({"question": request.question, "prior_turns": request.history,
                                  "request_id": request.request_id,
                                  "report_context": request.report_context.model_dump(exclude_none=True) if request.report_context else {}},
                                 config={"recursion_limit": 200})
    except Exception as exc:
        logger.exception("supervisor graph 실행 실패")
        raise HTTPException(status_code=500, detail="질문을 처리하는 중 오류가 발생했습니다.") from exc
    messages = [*request.history, {"question": request.question, "answer": state["answer"]}]
    plan=state.get('plan')
    report_results=[dict(task_id=t.id,**state['results'][t.id]) for t in plan.tasks if t.service=='report'] if plan else []
    return AskResponse(answer=state["answer"], finished=not state.get("blocked", False)
                       and not any(r['status'] in ('running','unknown') for r in report_results),
                       messages=messages,reports=report_results)


# Supervisor가 진입점이므로 /ui를 열면 시세/재무/보고서 질문이 모두 라우팅된다.
FRONTEND_DIR = ROOT.parent.parent / "frontend"
app.mount("/ui", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="ui")
