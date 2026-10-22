"""Python 실행기가 사용하는 내부 API 작업 구조. 종합 LLM 제출 스키마가 아니다."""
from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from quote_models import QuoteRequest
from history_models import HistoryRequest

class Period(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str  # 고객의 원래 시간 표현; 다른 task의 기간을 가져오지 않는다.
    kind: Literal["realtime", "range", "unspecified"] = "unspecified"
    start: date | None = None
    end: date | None = None

    @model_validator(mode="after")
    def check_dates(self):
        if self.kind == "range" and (not self.start or not self.end):
            raise ValueError("기간 조회에는 시작일과 종료일이 필요합니다")
        if self.start and self.end and self.start > self.end:
            raise ValueError("시작일이 종료일보다 늦습니다")
        return self


class ApiTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    question: str
    agent: Literal["market"]
    entity: str = ""  # 기업명/별칭 또는 시장 ID. 코드는 LLM이 만들지 않고 마스터에서 확인한다.
    target: str
    provides: str  # 한 task는 하나의 정보 종류. 여러 API/기간이면 별도 task로 분해한다.
    period: Period
    investor_type: str | None = None
    measure: str | None = None
    depends_on: list[str] = Field(default_factory=list)
    quote: QuoteRequest | None = None  # 첨부 표의 업무 분류와 요구 출력항목
    history: HistoryRequest | None = None

    @model_validator(mode='after')
    def exclusive_request(self):
        if self.quote and self.history:
            raise ValueError('하나의 Task는 spot quote 또는 history 중 하나만 가집니다.')
        return self


class ApiPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tasks: list[ApiTask] = Field(default_factory=list)
    clarifications: list[str] = Field(default_factory=list)
    refusal: str | None = None
    notes: list[str] = Field(default_factory=list)  # 종목명 보정 등 비차단 안내. clarifications와 구분.


