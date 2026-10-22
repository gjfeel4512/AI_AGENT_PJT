"""첨부 표의 업무 분류와 고객이 요구한 출력항목. API 입력값은 이 모델에서 추측하지 않는다."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    business: Literal['quote'] = 'quote'
    cardinality: Literal['single', 'multi'] = 'single'
    product: Literal['stock', 'etf'] = 'stock'
    price_kind: Literal['current', 'orderbook', 'expected', 'member', 'investor', 'nav', 'components'] = 'current'
    data_kind: Literal['spot', 'history'] = 'spot'
    series: Literal['time', 'day', 'week', 'month', 'year', 'minute'] = 'time'
    trade_session: Literal['regular', 'expected'] = 'regular'
    requested_fields: list[str] = Field(default_factory=lambda: ['price'])
    venue: Literal['AUTO', 'KRX', 'NXT', 'INTEGRATED'] = 'AUTO'
    # 기본 AUTO: 사용자 시간표의 시장을 조회한다. 명시한 거래소와 ETF의 실제 지원 범위는 우선한다.


    @model_validator(mode='after')
    def defaults_for_kind(self):
        if 'requested_fields' not in self.model_fields_set:
            self.requested_fields = {'current':['price'],'expected':['expected_price'],
                'orderbook':['orderbook'],'member':['member_flow'],'nav':['nav']}.get(self.price_kind,['price'])
        if self.price_kind=='expected':
            self.trade_session='expected'
        return self
