"""재무 Agent를 다른 Agent/외부에서 호출할 수 있게 하는 HTTP API.

agent/cli.py는 사람이 터미널에서 질문 하나 던지고 끝나는 1회성 실행용이라, 다른 Agent
(공시/시세)가 프로그램적으로 재무 Agent를 호출할 방법이 없었다. 여긴 그 반대로 항상
켜져 있는 서버다 - 로직은 전부 FinancialAgent에 그대로 위임하고, 요청/응답을 JSON으로
감싸는 얇은 레이어만 한다.

질문-답변은 "보내놓고 나중에 처리돼도 되는" 비동기가 아니라 호출한 쪽이 답을 바로
받아서 써야 하는 동기 호출이라 Kafka 같은 큐 대신 HTTP로 뒀다(요청/응답 1:1, 여러
소비자가 같이 볼 필요 없음, 버퍼링 필요한 트래픽 폭주 상황 아님).

실행: uvicorn agent.api:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agent.env import load_env
from agent.finance_agent import FinancialAgent
from agent.financial.dart_financials import FinancialClient
from agent.financial.tools import get_financial_statements_range

load_env()
logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="재무 Agent API")
# 화면(프론트) 도메인이 정해지면 ALLOWED_ORIGINS="https://foo.com,https://bar.com"로 설정.
# 기본값은 빈 리스트(전부 차단) - 와일드카드로 열어두면 ALB IP 제한을 나중에 풀었을 때
# 아무 사이트에서나 /ask(LLM 호출 비용), /financials(DART 레이트리밋)를 쓸 수 있게 된다.
_allowed_origins = [o for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o]
app.add_middleware(
    CORSMiddleware, allow_origins=_allowed_origins, allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
# 요청마다 새로 안 만든다 - DART corp_code 인덱스 등 인스턴스 내부 캐시가 요청 사이에 유지돼야
# 매번 재조회를 안 한다. uvicorn 기본(싱글 워커)에서는 공유해도 안전한 수준의 느슨한 동시성이면 충분.
_agent = FinancialAgent()
# FinancialClient()는 생성 시점에 DART_API_KEY(_SECRET_ARN)를 바로 읽는다 - import 시
# 모듈 전역에서 바로 만들면 그 환경변수가 없는 환경(CI 등)에서는 import 자체가 실패한다
# (agent.finance_agent.FinancialAgent._get_dart()와 같은 지연 생성 패턴을 그대로 따름).
_dart_client: Optional[FinancialClient] = None


def _get_dart_client() -> FinancialClient:
    global _dart_client
    if _dart_client is None:
        _dart_client = FinancialClient()  # /financials는 LLM을 안 거쳐서 FinancialAgent 내부 클라이언트와 별개로 둠
    return _dart_client


class AskRequest(BaseModel):
    # 길이 제한 없으면 호출하는 쪽이 통째로 거대한 질문/히스토리를 보내서 LLM 토큰 비용을
    # 그대로 증폭시킬 수 있다(보안 리뷰 지적) - 실제 질문/대화 길이를 넉넉히 덮으면서도
    # 상한을 둔다.
    question: str = Field(max_length=2000)
    # 이전 턴의 AskResponse.messages를 그대로 돌려보내면 그 대화에 이어서 답한다(생략하면
    # 새 대화). agent/cli.py의 REPL과 동일한 방식 - 서버는 세션을 안 들고 있고, 호출하는
    # 쪽(화면)이 history를 들고 있다가 매번 같이 보낸다. max_length=40은 user+assistant
    # 20턴 정도 - 그 이상 길어지면 화면 쪽에서 new 버튼으로 끊도록 유도.
    history: list[dict] = Field(default_factory=list, max_length=40)


class AskResponse(BaseModel):
    answer: str
    sources: list[dict]
    turns: int
    finished: bool
    # 다음 질문에서 history로 그대로 돌려보낼 전체 메시지 기록(이번 턴 포함).
    messages: list[dict]


class FinancialsRequest(BaseModel):
    company: str
    # 상한 없으면 큰 값 하나로 DART에 수만~수십만 건 호출이 나가 우리 서버(싱글 워커)와
    # DART API 키(공용 레이트리밋)를 동시에 묶어버린다 - 실제 쓰임(최근 몇 년치 리포트)엔 10이면 충분.
    years: int = Field(default=5, ge=1, le=10)


class FinancialsResponse(BaseModel):
    company: str
    stock_code: Optional[str] = None
    unit: Optional[str] = None
    years: Optional[dict] = None
    note: Optional[str] = None
    error: Optional[str] = None


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest) -> AskResponse:
    try:
        result = _agent.ask(request.question, history=request.history)
    except Exception as exc:
        # 원인(DART/DB 연결 문자열, 내부 경로 등이 섞인 예외 메시지일 수 있음)은 서버 로그에만
        # 남기고, 호출한 Agent/외부에는 일반화된 메시지만 돌려준다.
        logger.exception("agent.ask 실패")
        raise HTTPException(status_code=500, detail="질문을 처리하는 중 오류가 발생했습니다.") from exc
    return AskResponse(answer=result.answer, sources=result.sources, turns=result.turns,
                       finished=result.finished, messages=result.messages)


@app.post("/financials", response_model=FinancialsResponse, response_model_exclude_none=True)
def financials(request: FinancialsRequest) -> FinancialsResponse:
    """최근 N개년 매출액/영업이익/당기순이익만 구조화해서 돌려준다 - 리포트 등에서 숫자를
    그대로 쓰려는 다른 Agent용. /ask는 자연어 답변이라 숫자를 안정적으로 파싱하기 어렵다."""
    try:
        result = get_financial_statements_range(_get_dart_client(), request.company, request.years)
    except Exception as exc:
        logger.exception("get_financial_statements_range 실패")
        raise HTTPException(status_code=500, detail="데이터를 가져오는 중 오류가 발생했습니다.") from exc
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return FinancialsResponse(**result)


# Serve the production frontend from the same origin as /ask.
# Relative to this file, independent of the launch working directory.
FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"
app.mount("/ui", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="ui")
