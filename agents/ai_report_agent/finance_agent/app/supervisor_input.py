"""Versioned Supervisor -> report wire contract; validates only, performs no I/O."""
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from pydantic import Field, HttpUrl, model_validator
from .schemas import StrictModel, Financial, KST


class InputSource(StrictModel):
    source_id: str = Field(min_length=1, max_length=200)
    url: HttpUrl
    provider: str = Field(min_length=1, max_length=100)
    published_at: datetime

    @model_validator(mode='after')
    def aware(self):
        if self.published_at.tzinfo is None:
            raise ValueError('출처 공개일에는 시간대가 필요합니다')
        return self


class SuppliedFinancial(StrictModel):
    company_code: str = Field(pattern=r'^\d{6}$')
    financial: Financial
    source: InputSource

    @model_validator(mode='after')
    def finite(self):
        if not self.financial.value.is_finite():
            raise ValueError('유한한 재무 금액이 필요합니다')
        return self


class SuppliedMarketValue(StrictModel):
    company_code: str = Field(pattern=r'^\d{6}$')
    metric: str = Field(min_length=1, max_length=100)
    value: Decimal = Field(allow_inf_nan=False)
    unit: str = Field(min_length=1, max_length=30)
    observed_at: datetime
    source: InputSource

    @model_validator(mode='after')
    def aware(self):
        if self.observed_at.tzinfo is None:
            raise ValueError('시장 자료 관측 시각에는 시간대가 필요합니다')
        return self


class UpstreamResult(StrictModel):
    task_id: str = Field(min_length=1, max_length=100)
    service: Literal['financial', 'api']
    status: Literal['ok', 'partial', 'failed', 'not_connected', 'needs_input']
    financials: list[SuppliedFinancial] = Field(default_factory=list, max_length=30)
    market_values: list[SuppliedMarketValue] = Field(default_factory=list, max_length=100)
    note: str = Field(default='', max_length=4000)

    @model_validator(mode='after')
    def status_and_service(self):
        if self.status not in ('ok', 'partial') and (self.financials or self.market_values):
            raise ValueError('실패·미연결 자료를 확인된 데이터로 전달할 수 없습니다')
        if self.service != 'financial' and self.financials:
            raise ValueError('재무 자료는 financial 담당 결과로 전달하세요')
        if self.service != 'api' and self.market_values:
            raise ValueError('시장 자료는 api 담당 결과로 전달하세요')
        return self


class SupervisorReportInput(StrictModel):
    schema_version: Literal['1.0'] = '1.0'
    request_id: str = Field(pattern=r'^[A-Za-z0-9_-]{8,100}$')
    task_id: str = Field(min_length=1, max_length=100)
    company: str = Field(pattern=r'^\d{6}$')
    as_of: date
    prompt: str = Field(min_length=1, max_length=1000)
    focus: list[Literal['financials', 'issues', 'positives', 'risks']] = Field(default_factory=list, max_length=4)
    news_days: int = Field(default=7, ge=1, le=365)
    disclosure_days: int = Field(default=90, ge=1, le=730)
    mode: Literal['live'] = 'live'
    writer: Literal['template', 'bedrock'] = 'template'
    persist_financials: Literal[False] = False
    upstream: list[UpstreamResult] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def consistent_inputs(self):
        if not self.prompt.strip():
            raise ValueError('분석 요청이 비어 있습니다')
        if len(self.focus) != len(set(self.focus)):
            raise ValueError('분석 항목 중복')
        ids = [item.task_id for item in self.upstream]
        if len(ids) != len(set(ids)) or self.task_id in ids:
            raise ValueError('선행 작업 ID 중복 또는 자기 참조')
        if sum(len(r.financials) for r in self.upstream)>30 or sum(len(r.market_values) for r in self.upstream)>100:
            raise ValueError('전체 선행 자료 한도 초과')
        seen = set()
        source_metadata = {}
        for result in self.upstream:
            for item in [*result.financials, *result.market_values]:
                if item.company_code != self.company:
                    raise ValueError('선행 자료의 기업이 요청 기업과 다릅니다')
                source = item.source
                if source.published_at.astimezone(KST).date() > self.as_of:
                    raise ValueError('기준일 이후 공개된 자료')
                previous = source_metadata.setdefault(source.source_id, source)
                if previous != source:
                    raise ValueError('같은 출처 ID의 메타데이터가 다릅니다')
                if isinstance(item, SuppliedFinancial):
                    f = item.financial
                    if f.year > self.as_of.year or f.year < 1900:
                        raise ValueError('재무 연도 오류')
                    key = ('financial', f.metric, f.year, f.quarter, f.period, f.basis)
                else:
                    if item.observed_at.astimezone(KST).date() > self.as_of:
                        raise ValueError('기준일 이후 관측된 시장 자료')
                    key = ('market', item.metric, item.observed_at)
                if key in seen:
                    raise ValueError('같은 항목·기간의 중복 자료는 상위 담당에서 조정하세요')
                seen.add(key)
        return self
