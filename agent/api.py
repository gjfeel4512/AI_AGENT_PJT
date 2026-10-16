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

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from agent.env import load_env
from agent.finance_agent import FinancialAgent

load_env()
logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="재무 Agent API")
# 요청마다 새로 안 만든다 - DART corp_code 인덱스 등 인스턴스 내부 캐시가 요청 사이에 유지돼야
# 매번 재조회를 안 한다. uvicorn 기본(싱글 워커)에서는 공유해도 안전한 수준의 느슨한 동시성이면 충분.
_agent = FinancialAgent()


class AskRequest(BaseModel):
    question: str


class AskResponse(BaseModel):
    answer: str
    sources: list[dict]
    turns: int
    finished: bool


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
