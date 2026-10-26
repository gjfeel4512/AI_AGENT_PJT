"""재무 Agent를 다른 Agent/외부에서 호출할 수 있게 하는 HTTP API.
로직은 FinancialAgent에 위임하고 요청/응답만 JSON으로 감싼다.

실행: uvicorn agent.api:app --host 0.0.0.0 --port 8010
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
# 기본값은 전부 차단 - 화면 도메인이 정해지면 ALLOWED_ORIGINS="https://foo.com"로 설정.
_allowed_origins = [o for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o]
app.add_middleware(
    CORSMiddleware, allow_origins=_allowed_origins, allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
_agent = FinancialAgent()  # 요청마다 새로 만들지 않음 - DART corp_code 인덱스 캐시 유지
# 지연 생성: 모듈 전역에서 바로 만들면 DART_API_KEY 없는 환경(CI 등)에서 import가 깨진다.
_dart_client: Optional[FinancialClient] = None


def _get_dart_client() -> FinancialClient:
    global _dart_client
    if _dart_client is None:
        _dart_client = FinancialClient()
    return _dart_client


class AskRequest(BaseModel):
    question: str = Field(max_length=2000)  # LLM 토큰 비용 증폭 방지
    # 이전 턴의 AskResponse.messages를 그대로 돌려보내면 대화가 이어진다(생략하면 새 대화).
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
    years: int = Field(default=5, ge=1, le=10)  # 상한 없으면 DART 레이트리밋을 다 써버림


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
        # 원인(DART/DB 연결 정보 등)은 로그에만 남기고 호출자에는 일반화된 메시지만 반환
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


# /ask와 같은 origin에서 화면을 서빙한다.
FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"
app.mount("/ui", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="ui")
