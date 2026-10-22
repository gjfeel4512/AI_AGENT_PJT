"""API 담당 LLM: 필요한 reference만 읽고 의미를 분류한다. API 선택은 Python이 한다."""
from datetime import date,time
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,model_validator

from api_models import ApiTask,ApiPlan,Period
from api_validation import normalize_api_tasks,validate_plan
from quote_models import QuoteRequest
from history_models import HistoryRequest
from execution_trace import traced
from harness import read_agent,read_reference,reference_index,lookup_master
from master.lookup import MasterIndex
from llm_client import run_tool_agent,tool_definition
from capability_catalog import check_capability,describe_outputs


class ApiIntent(BaseModel):
    model_config=ConfigDict(extra='forbid')
    question: str
    entity: str
    product: Literal['auto','stock','etf','sector','other']='auto'
    topic: Literal['price','orderbook','expected_price','investor_flow','nav','program_flow',
                   'foreign_broker_flow','member_flow','credit_balance','components']='price'
    data_kind: Literal['spot','history']='spot'
    series: Literal['time','minute','hour','day','week','month','year']='time'
    interval: int=Field(default=1,ge=1,le=120)
    start_date: date|None=None
    end_date: date|None=None
    start_time: time|None=None
    end_time: time|None=None
    requested_fields: list[str]=Field(default_factory=list)
    investor_types: list[Literal['foreign','institution','individual']]=Field(default_factory=list)
    venue: Literal['AUTO','KRX','NXT','INTEGRATED']='AUTO'
    adjusted: bool=True

    @model_validator(mode='after')
    def preserve_time_intent(self):
        if self.data_kind=='spot' and (self.series!='time' or any(value is not None for value in
                (self.start_date,self.end_date,self.start_time,self.end_time))):
            raise ValueError('spot에는 기간·봉 주기를 넣지 않습니다. 과거/기간 조회는 history로 분류하세요.')
        return self


class ApiAnalysis(BaseModel):
    model_config=ConfigDict(extra='forbid')
    requests: list[ApiIntent]=Field(default_factory=list)
    clarifications: list[str]=Field(default_factory=list)
    notes: list[str]=Field(default_factory=list)
    unsupported: str|None=None


REQUIRED_SPOT={'price':'current-price','orderbook':'orderbook-expected','expected_price':'orderbook-expected',
               'member_flow':'member','investor_flow':None}


def required_references(intent):
    if intent.data_kind=='history':
        return {('kis-history','references/range-rules.md'),('kis-history','references/data-types.md')}
    if intent.product=='sector':return {('kis-price','references/price.md')}
    if intent.topic=='investor_flow':return {('kis-investor-flow','references/flow.md')}
    name=REQUIRED_SPOT.get(intent.topic,'current-price')
    result={('kis-single-quote',f'references/{name}.md')}
    if intent.product=='etf':result.add(('kis-single-quote','references/etf.md'))
    return result


@traced('api_analyzer.py · analyze_api')
def analyze_api(question,onto,llm,model,*,today=None):
    string={'type':'string'}
    query={key:string for key in ('product','topic','data_kind','series')}
    def validate(analysis,consulted):
        if not analysis.requests and not analysis.clarifications and not analysis.unsupported:
            raise ValueError('조회 요청 또는 확인/미지원 사유가 필요합니다')
        read={(c['input']['skill'],c['input']['path']) for c in consulted if c['tool']=='read_reference'}
        needed=set().union(*(required_references(item) for item in analysis.requests)) if analysis.requests else set()
        if needed-read:raise ValueError('제출 전에 해당 reference를 읽으세요: '+str(sorted(needed-read)))
        if analysis.unsupported and not any(c['tool']=='check_capability' for c in consulted):
            raise ValueError('미지원 판단은 check_capability로 등록된 지원 범위를 확인한 뒤 제출하세요')
    payload={'question':question,'today':str(today or date.today()),'reference_index':reference_index(),
             'entity_candidates':{kind:MasterIndex(onto.stocks,onto.sectors).question_matches(question,kind)
                                  for kind in ('stock','sector')}}
    analysis,consulted=run_tool_agent(llm,model,system=read_agent('api'),payload=payload,
        output_model=ApiAnalysis,submit_name='submit_api_analysis',max_rounds=10,validate=validate,
        tools=[tool_definition('read_reference','목차에서 선택한 업무 reference 읽기',{'skill':string,'path':string},['skill','path']),
               tool_definition('lookup_master','CSV에서 정확한 종목·업종 이름이나 오타 추천 찾기',{'name':string,'kind':{'type':'string','enum':['stock','sector']}},['name','kind']),
               tool_definition('check_capability','분류 조건의 API 지원 후보 확인',query),
               tool_definition('describe_outputs','해당 분류에서 요청할 수 있는 출력 열 확인',query)],
        handlers={'read_reference':read_reference,'lookup_master':lambda **args:lookup_master(onto,**args),
                  'check_capability':lambda **args:check_capability(onto,**args),
                  'describe_outputs':lambda **args:describe_outputs(onto,**args)})
    return analysis


@traced('api_analyzer.py · materialize_request')
def materialize_request(intent,onto,task_id):
    """상품·코드 출처를 Python이 확인한 뒤 내부 작업 구조로 변환한다. 요청마다 실패를 분리한다."""
    target='sector' if intent.product=='sector' else 'market' if intent.product=='other' else 'stock'
    product=intent.product
    if target=='stock':
        stock=MasterIndex(onto.stocks,onto.sectors).resolve(intent.entity,'stock')
        actual={'ST':'stock','EF':'etf'}.get(stock.get('group'))
        if actual is None:raise ValueError('지원하지 않는 CSV 상품구분')
        if product!='auto' and product!=actual:raise ValueError('요청 상품과 CSV 상품구분이 다릅니다')
        product=actual
    elif target=='sector':MasterIndex(onto.stocks,onto.sectors).resolve(intent.entity,'sector')
    elif intent.entity not in onto.markets:raise ValueError('미등록 시장')
    task=ApiTask(id=task_id,question=intent.question,agent='market',entity=intent.entity,target=target,
                 provides=intent.topic,period=Period(text='요청에서 해석한 기간'),
                 investor_type=intent.investor_types[0] if len(intent.investor_types)==1 else None)
    if intent.data_kind=='history':
        if target!='stock':raise ValueError('history는 현재 종목 대상만 지원합니다')
        kind={'price':'price','investor_flow':'investor','program_flow':'program','foreign_broker_flow':'foreign_broker',
              'member_flow':'member','credit_balance':'credit','nav':'nav'}.get(intent.topic)
        if kind is None:raise ValueError('이 지표의 history는 미지원입니다')
        task.history=HistoryRequest(product=product,data_type=kind,series=intent.series,interval=intent.interval,
            start_date=intent.start_date,end_date=intent.end_date,start_time=intent.start_time,end_time=intent.end_time,
            requested_fields=intent.requested_fields,investor_types=intent.investor_types,
            venue=intent.venue,adjusted=intent.adjusted)
    elif target=='stock':
        kind={'price':'current','orderbook':'orderbook','expected_price':'expected','member_flow':'member'}.get(intent.topic)
        if kind is None:raise ValueError('이 지표는 spot 실행 경로가 없습니다. 지원되는 history를 지정해주세요.')
        fields=intent.requested_fields or [{'price':'price'}.get(intent.topic,intent.topic)]
        task.quote=QuoteRequest(product=product,price_kind=kind,requested_fields=fields,venue=intent.venue)
    else:
        task.period.kind='realtime'
    normalize_api_tasks(ApiPlan(tasks=[task]),onto)
    validate_plan(ApiPlan(tasks=[task]),onto)
    return task
