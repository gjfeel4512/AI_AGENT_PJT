"""입력, 공개 자료, 계산 결과와 보고서의 계약."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

KST = timezone(timedelta(hours=9))

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')

class Request(StrictModel):
    company: str = Field(min_length=1, max_length=100)
    as_of: date
    news_days: int = Field(default=7, ge=1, le=365)
    disclosure_days: int = Field(default=90, ge=1, le=730)

class Financial(StrictModel):
    metric: str
    value: Decimal
    unit: Literal['억원', '백만원', '원']
    basis: Literal['연결', '별도']
    year: int
    quarter: int = Field(ge=1, le=4)
    period: Literal['분기', '누적']

class MarketObservation(StrictModel):
    metric: str
    value: Decimal = Field(allow_inf_nan=False)
    unit: str
    observed_at: datetime

    @model_validator(mode='after')
    def aware(self):
        if self.observed_at.tzinfo is None:
            raise ValueError('시장 관측 시각에는 시간대가 필요합니다')
        return self


class Evidence(StrictModel):
    source_id: str
    company_code: str
    kind: Literal['news', 'disclosure', 'financial']
    title: str
    url: HttpUrl
    published_at: datetime
    event_date: date | None = None
    collected_at: datetime
    coverage: Literal['body', 'summary', 'title']
    content: str
    event_id: str
    financial: Financial | None = None
    market: MarketObservation | None = None
    published_precision: Literal['datetime', 'date'] = 'datetime'
    provider: str = 'sample'
    earnings_status: Literal['preliminary', 'announced'] | None = None

    @model_validator(mode='after')
    def aware_times(self):
        if self.published_at.tzinfo is None or self.collected_at.tzinfo is None:
            raise ValueError('발표일과 수집일에는 시간대가 필요합니다')
        if (self.kind == 'financial') != (self.financial is not None):
            raise ValueError('재무자료에는 재무정보가 필요합니다')
        return self

class Reasoning(StrictModel):
    basis: str = Field(min_length=1)
    impact: str = Field(min_length=1)
    counterpoint: str = Field(min_length=1)
    condition: str = Field(min_length=1)
    evidence_quote: str | None = None

    def narrative(self):
        return '\n'.join(f'{label}: {value}' for label, value in (
            ('확인된 근거', self.basis), ('사업 영향 해석', self.impact),
            ('반대 근거·한계', self.counterpoint), ('확인할 조건', self.condition)))

class Claim(StrictModel):
    text: str
    kind: Literal['fact', 'interpretation']
    source_ids: list[str] = Field(min_length=1)
    reasoning: Reasoning | None = None
    heading: str | None = None

    @model_validator(mode='after')
    def reasoning_is_visible(self):
        # 수치 검사와 다운로드가 UI와 같은 전체 분석을 보도록 한다.
        if self.reasoning is not None:
            self.text = self.reasoning.narrative()
        return self

class Comparison(StrictModel):
    metric: str
    current: Decimal
    previous: Decimal | None
    yoy_percent: Decimal | None
    unit: str
    basis: str
    period: str
    year: int
    quarter: int
    source_ids: list[str]
    note: str

class Execution(StrictModel):
    mode: Literal['mock', 'live', 'public', 'replay']
    tools: list[str]
    tool_calls: int
    llm_calls: int
    paid_llm_calls: int = 0
    tokens: dict[str, int] | None = None
    collected_documents: int
    evidence_characters: int
    cache_hits: int
    elapsed_seconds: float
    trace: list[str]
    model_provider: str = 'mock'
    search_provider: str = 'local'
    http_calls: int = 0
    http_cache_hits: int = 0
    embedding_calls: int = 0

class AnalysisStatus(StrictModel):
    issues: Literal['not_requested', 'not_run', 'supported', 'insufficient_evidence', 'filtered_out'] = 'insufficient_evidence'
    positives: Literal['not_requested', 'not_run', 'supported', 'insufficient_evidence', 'filtered_out']
    risks: Literal['not_requested', 'not_run', 'supported', 'insufficient_evidence', 'filtered_out']

class EvidenceSpan(StrictModel):
    source_id: str
    field: Literal['title', 'content']
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    text: str = Field(min_length=1)
    coverage: Literal['body', 'summary', 'title']

class ClaimSupport(StrictModel):
    section: Literal['summary', 'issues', 'positives', 'risks']
    index: int = Field(ge=0)
    status: Literal['located', 'not_located']
    excerpts: list[EvidenceSpan] = Field(default_factory=list)
    calculation_source_ids: list[str] = Field(default_factory=list)
    # 구절 위치와 계산 참조를 제공하며 문장 전체의 의미적 함의를 인증하지 않는다.
    method: Literal['lexical_reference'] = 'lexical_reference'

class EventGroup(StrictModel):
    event_id: str
    title: str
    source_ids: list[str] = Field(min_length=1)
    grouping_basis: Literal['provider_event_id', 'similar_title_and_date', 'single_source']
    provisional: bool = True

class RetrievalReview(StrictModel):
    query: str
    topics: list[str]
    excluded_topics: list[str] = Field(default_factory=list)
    queries: list[str]
    rounds: int = Field(ge=1)
    max_rounds: int = Field(ge=1, le=3)
    status: Literal['covered', 'partial', 'abstained']
    unanswered_topics: list[str]
    excluded: list[dict[str, str]] = Field(default_factory=list)
    additional_news_queries: list[str] = Field(default_factory=list)
    limitation: str = '요청 주제의 어휘 일치와 자료 확보 범위 점검이며 전체 사실성/의미 관련성 보증이 아님'

    @model_validator(mode='after')
    def bounded_rounds(self):
        if self.rounds > self.max_rounds or len(self.queries) != self.rounds:
            raise ValueError('검색 회차 상한 또는 기록 불일치')
        if not set(self.unanswered_topics) <= set(self.topics):
            raise ValueError('확보하지 못한 요청 주제 오류')
        return self

class Indicator(StrictModel):
    metric: str
    value: Decimal | None = None
    unit: Literal['억원', '%'] = '억원'
    year: int | None = None
    quarter: int | None = Field(default=None, ge=1, le=4)
    period: Literal['누적', '기말', '미확인'] = '미확인'
    basis: Literal['연결', '별도'] | None = None
    status: Literal['confirmed', 'unavailable', 'fetch_failed', 'not_comparable', 'not_disclosed']
    source_ids: list[str] = Field(default_factory=list)
    yoy_percent: Decimal | None = None
    comparison_note: str = ''
    note: str

    @model_validator(mode='after')
    def confirmed_value(self):
        if self.status == 'confirmed' and (self.value is None or not self.source_ids
                or self.year is None or self.quarter is None or self.basis is None):
            raise ValueError('확인 지표의 값·기간·기준·출처 필요')
        if self.status != 'confirmed' and self.value is not None:
            raise ValueError('미확인 지표에 값 사용 불가')
        return self


class Report(StrictModel):
    label: Literal['데모·합성 데이터', '실제 공개자료·LLM 미사용', '실제 공개자료·AI 초안', '실제 기업명·합성 API 응답 테스트'] = '데모·합성 데이터'
    company_name: str
    company_code: str
    as_of: date
    data_scope: str
    summary: list[Claim]
    financials: list[Comparison]
    indicators: list[Indicator] = Field(default_factory=list)
    issues: list[Claim]
    positives: list[Claim]
    risks: list[Claim]
    watch_items: list[str]
    uncertainties: list[str]
    sources: list[Evidence]
    financial_history_sources: list[Evidence] = Field(default_factory=list)
    supplied_sources: list[Evidence] = Field(default_factory=list)
    execution: Execution
    analysis_status: AnalysisStatus | None = None
    requested_sections: list[Literal['financials', 'issues', 'positives', 'risks']] | None = None
    retrieval: RetrievalReview | None = None
    business_research: dict | None = None
    editorial: dict | None = None
    events: list[EventGroup] = Field(default_factory=list)
    claim_support: list[ClaimSupport] = Field(default_factory=list)

    @model_validator(mode='after')
    def source_links(self):
        supplied = self.supplied_sources
        if len(supplied)>130 or len({s.source_id for s in supplied})!=len(supplied):
            raise ValueError('선행 자료 수 또는 중복 오류')
        if any(s.company_code!=self.company_code or s.published_at.astimezone(KST).date()>self.as_of
               or (s.market and s.market.observed_at.astimezone(KST).date()>self.as_of) for s in supplied):
            raise ValueError('선행 자료 기업·기준일 오류')
        history = self.financial_history_sources
        if len(history) > 30 or len({s.source_id for s in history}) != len(history):
            raise ValueError('연간 재무자료 수 또는 중복 오류')
        if any(s.company_code != self.company_code or not s.financial or s.financial.quarter != 4
               or s.financial.period != '누적' or s.financial.year > self.as_of.year
               or s.published_at.astimezone(KST).date() > self.as_of for s in history):
            raise ValueError('연간 재무자료 기업·기간 오류')
        ids = {s.source_id for s in self.sources}
        if len(ids) != len(self.sources):
            raise ValueError('source_id 중복')
        if any(s.company_code != self.company_code or
               s.published_at.astimezone(KST).date() > self.as_of for s in self.sources):
            raise ValueError('다른 기업 또는 미래 출처')
        for item in [*self.summary, *self.issues, *self.positives, *self.risks, *self.financials, *self.indicators]:
            if not set(item.source_ids).issubset(ids):
                raise ValueError('존재하지 않는 source_id')
        by_id = {s.source_id: s for s in self.sources}
        if self.editorial:
            if self.editorial.get('status') not in ('approved','needs_revision','not_reviewed'):
                raise ValueError('편집 검토 상태 오류')
            if self.editorial['status'] == 'approved':
                history = self.editorial.get('history',[])
                if not history or history[-1].get('status') != 'approved':
                    raise ValueError('편집 승인 기록 없음')
                last = history[-1]
                expected = {(s,i) for s in ('summary','issues','positives','risks') for i,_ in enumerate(getattr(self,s))}
                actual = [(c['section'],c['index']) for c in last['claims']]
                if (len(actual) != len(set(actual)) or set(actual) != expected
                        or any(c['verdict'] != 'supported' for c in last['claims'])
                        or min(last[k] for k in ('evidence','causality','business_specificity','uncertainty','usefulness')) < 3):
                    raise ValueError('편집 승인과 최종 주장 불일치')
        if self.business_research:
            for search in self.business_research.get('news_searches',[]):
                if not set(search['selected_source_ids']) <= ids:
                    raise ValueError('사업 뉴스 검색 출처 오류')
            for area in self.business_research.get('areas', []):
                if not set(area['anchor_source_ids'] + area['related_source_ids']) <= ids:
                    raise ValueError('사업 조사 출처 오류')
                for span in area['excerpts']:
                    source = by_id.get(span['source_id'])
                    if (source is None or source.kind != 'disclosure' or source.coverage != 'body'
                            or not 0 <= span['start'] < span['end'] <= len(source.content)
                            or source.content[span['start']:span['end']] != span['text']):
                        raise ValueError('사업 조사 구절이 원문과 다름')
        for group in self.events:
            if len(group.source_ids) != len(set(group.source_ids)) or not set(group.source_ids) <= ids:
                raise ValueError('사건 묶음의 source_id 오류')
        support_keys = set()
        for support in self.claim_support:
            key = (support.section, support.index)
            if key in support_keys or support.index >= len(getattr(self, support.section)):
                raise ValueError('근거 구절의 주장 위치 오류')
            support_keys.add(key)
            claim = getattr(self, support.section)[support.index]
            if (support.status == 'located') != bool(support.excerpts):
                raise ValueError('근거 구절 상태 불일치')
            if not set(support.calculation_source_ids) <= set(claim.source_ids):
                raise ValueError('계산 참조 출처 오류')
            if support.calculation_source_ids and not any(set(c.source_ids) == set(support.calculation_source_ids) for c in self.financials):
                raise ValueError('계산 참조 결과 없음')
            for span in support.excerpts:
                if span.source_id not in claim.source_ids or span.source_id not in by_id:
                    raise ValueError('근거 구절의 source_id 오류')
                source = by_id[span.source_id]
                text = getattr(source, span.field)
                if not 0 <= span.start < span.end <= len(text) or span.coverage != source.coverage or text[span.start:span.end] != span.text:
                    raise ValueError('근거 구절이 원문과 다름')
        if self.analysis_status:
            for section in ('positives', 'risks'):
                status = getattr(self.analysis_status, section)
                if (status == 'supported') != bool(getattr(self, section)):
                    raise ValueError('분석 상태와 요인 목록 불일치')
        return self
