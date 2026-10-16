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
from typing import Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from agent.env import load_env
from agent.finance_agent import FinancialAgent
from agent.financial.dart_financials import FinancialClient
from agent.financial.tools import get_financial_statements_range

load_env()
logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="재무 Agent API")
# 요청마다 새로 안 만든다 - DART corp_code 인덱스 등 인스턴스 내부 캐시가 요청 사이에 유지돼야
# 매번 재조회를 안 한다. uvicorn 기본(싱글 워커)에서는 공유해도 안전한 수준의 느슨한 동시성이면 충분.
_agent = FinancialAgent()
_dart_client = FinancialClient()  # /financials는 LLM을 안 거쳐서 FinancialAgent 내부 클라이언트와 별개로 둠


class AskRequest(BaseModel):
    question: str


class AskResponse(BaseModel):
    answer: str
    sources: list[dict]
    turns: int
    finished: bool


class FinancialsRequest(BaseModel):
    company: str
    years: int = 5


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
        result = _agent.ask(request.question)
    except Exception as exc:
        # 원인(DART/DB 연결 문자열, 내부 경로 등이 섞인 예외 메시지일 수 있음)은 서버 로그에만
        # 남기고, 호출한 Agent/외부에는 일반화된 메시지만 돌려준다.
        logger.exception("agent.ask 실패")
        raise HTTPException(status_code=500, detail="질문을 처리하는 중 오류가 발생했습니다.") from exc
    return AskResponse(answer=result.answer, sources=result.sources, turns=result.turns, finished=result.finished)


@app.post("/financials", response_model=FinancialsResponse, response_model_exclude_none=True)
def financials(request: FinancialsRequest) -> FinancialsResponse:
    """최근 N개년 매출액/영업이익/당기순이익만 구조화해서 돌려준다 - 리포트 등에서 숫자를
    그대로 쓰려는 다른 Agent용. /ask는 자연어 답변이라 숫자를 안정적으로 파싱하기 어렵다."""
    try:
        result = get_financial_statements_range(_dart_client, request.company, request.years)
    except Exception as exc:
        logger.exception("get_financial_statements_range 실패")
        raise HTTPException(status_code=500, detail="데이터를 가져오는 중 오류가 발생했습니다.") from exc
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return FinancialsResponse(**result)
