"""LLM은 기간·대상만 해석하고 API와 코드는 Python이 결정한다."""
from datetime import date, time
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class HistoryRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    business: Literal['quote'] = 'quote'
    cardinality: Literal['single'] = 'single'
    product: Literal['stock', 'etf'] = 'stock'
    data_kind: Literal['history'] = 'history'
    data_type: Literal['price', 'investor', 'nav', 'program', 'foreign_broker', 'member', 'credit'] = 'price'
    series: Literal['time', 'minute', 'hour', 'day', 'week', 'month', 'year'] = 'day'
    interval: int = Field(default=1, ge=1, le=120)
    start_date: date | None = None
    end_date: date | None = None
    start_time: time | None = None
    end_time: time | None = None
    requested_fields: list[str] = Field(default_factory=list)
    investor_types: list[Literal['foreign', 'institution', 'individual']] = Field(default_factory=list)
    venue: Literal['AUTO', 'KRX', 'NXT', 'INTEGRATED'] = 'AUTO'
    adjusted: bool = True

    @model_validator(mode='after')
    def validate_range(self):
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError('history 시작일이 종료일보다 늦습니다')
        for value in (self.start_time, self.end_time):
            if value and value.tzinfo is not None:
                raise ValueError('history 시각은 한국시간 HH:MM:SS로 입력합니다')
            if value and value.microsecond:
                raise ValueError('history 시각은 초 단위까지만 지원합니다')
        return self
