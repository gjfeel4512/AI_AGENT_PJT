"""태원님 Supervisor를 HTTP로 노출한다 - 화면(frontend)이 /ask 한 곳에서 시세/재무
질문을 전부 보내고, 실제 라우팅(시세 vs 재무)은 workflow.py의 Supervisor가 결정한다.

구조 차이 옵션 C 결정(agent/docs/architecture_options.md)에 따라 재무 Agent(agent/api.py)
와는 독립된 프로세스/포트로 띈다 - Supervisor는 재무 Agent를 HTTP로 호출할 뿐, 같은
파드/프로세스에 흡수하지 않는다.

실행: cd sample/invest_agent_new && python -m uvicorn api:app --host 0.0.0.0 --port 8020
사전 준비: sample/.env에 APP_KEY_REAL/APP_SECRET_REAL(KIS)만 필요 - LLM은 재무 Agent와
똑같이 AWS Bedrock을 쓰므로(llm_bedrock.py) ANTHROPIC_API_KEY는 안 받아도 된다. AWS
자격증명은 환경에 이미 있는 것(~/.aws/credentials 등)을 그대로 씀. 최초 기동 시 KIS
마스터 데이터(종목/업종/캘린더)를 실제로 받아오므로 몇 초 걸릴 수 있다 - 이후엔 당일
캐시를 재사용한다.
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
    # (agent/api.py 참고) - Supervisor가 들고 다니는 단순 {question, answer} 쌍에서 매번
    # 새로 구성한다. tool 호출 내부 기록은 없어도 자연어 질문-답변만으로 문맥 파악은 충분하다.
    history = []
    for turn in prior_turns:
        history.append({"role": "user", "content": turn["question"]})
        history.append({"role": "assistant", "content": turn["answer"]})
    response = requests.post(f"{FINANCE_TEAM_AGENT_URL}/ask",
                             # 재무 Agent 프로세스가 막 뜬 직후 첫 요청은(DART corp_code
                             # 인덱스 로드 등 1회성 초기화) 90초 가까이 걸릴 수 있다
                             # (실측: 88초) - 그 뒤엔 캐시돼서 몇 초로 줄어든다.
                             json={"question": task.question, "history": history}, timeout=120)
    response.raise_for_status()
    data=response.json()
    if isinstance(data.get('report_input'),dict):
        return {'status':'ok','answer':data.get('answer',''), 'report_input':data['report_input']}
    return data['answer']


# 인증/마스터데이터/ontology는 전부 KIS·네트워크를 실제로 건드리는 무거운 초기화라
# import 시점(모듈 레벨)이 아니라 서버가 실제로 뜰 때(lifespan)만 실행한다 - 이렇게 안 하면
# 이 모듈을 그냥 import만 해도(예: 다른 테스트 수집 중) KIS 자격증명 없는 환경에서 깨진다.
_state: dict = {"onto": None, "auth": None}
# agent/api.py의 BEDROCK_MODEL_ID와 같은 모양(크로스리전 추론 프로필 ID) - on-demand
# invocation은 지원 안 해서 us./global. 접두사가 필요하다.
_model = os.getenv("BEDROCK_MODEL_ID", "us.anthropic.claude-haiku-5-5")


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["auth"] = KisAuth.from_env()
    initialize_masters(ROOT, auth=_state["auth"])
    _state["onto"] = load(ROOT)
    yield


app = FastAPI(title="투자 Supervisor API", lifespan=lifespan)
# 화면(프론트) 도메인이 정해지면 ALLOWED_ORIGINS="https://foo.com"로 설정 - agent/api.py와
# 동일한 기본값(전부 차단) 정책.
_allowed_origins = [o for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o]
app.add_middleware(
    CORSMiddleware, allow_origins=_allowed_origins, allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class ReportContext(BaseModel):
    company: str = Field(pattern=r'^\d{6}$')
    as_of: date | None = None


class AskRequest(BaseModel):
    # agent/api.py와 동일한 상한 이유(입력 크기로 LLM 비용 증폭 방지).
    question: str = Field(max_length=2000)
    # 이전 턴의 AskResponse.messages를 그대로 돌려보내면 그 대화에 이어서 답한다(생략하면
    # 새 대화) - agent/api.py와 동일한 무상태 패턴. 각 항목은 {"question":str,"answer":str}.
    history: list[dict] = Field(default_factory=list, max_length=20)
    request_id: str | None = Field(default=None, pattern=r'^[A-Za-z0-9_-]{8,100}$')
    report_context: ReportContext | None = None


class AskResponse(BaseModel):
    answer: str
    reports: list[dict] = Field(default_factory=list)
    # 재무 Agent의 출처(sources)는 여기까지 안 올라온다 - ask_financial_agent()가 answer
    # 텍스트만 받아오므로. 화면 응답 모양만 agent/api.py와 맞춘다.
    sources: list[dict] = Field(default_factory=list)
    finished: bool = True
    # 다음 질문에서 history로 그대로 돌려보낼 전체 턴 기록(이번 턴 포함).
    messages: list[dict] = Field(default_factory=list)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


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


# 재무 Agent(agent/api.py)와 동일한 production 화면을 여기서도 서빙한다 - 화면은 이제
# Supervisor가 진입점이라 /ui를 열면 시세/재무 질문 둘 다 라우팅된다.
FRONTEND_DIR = ROOT.parent.parent / "frontend"
app.mount("/ui", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="ui")
