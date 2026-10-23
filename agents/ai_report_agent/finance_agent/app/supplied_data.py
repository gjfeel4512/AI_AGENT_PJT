"""Turn validated upstream values into immutable report evidence, without I/O."""
import hashlib
from datetime import datetime
from .schemas import Evidence, MarketObservation, KST


def to_evidence(upstream):
    sources=[]
    for result in upstream:
        for item in [*result.financials,*result.market_values]:
            source=item.source
            digest=hashlib.sha256(item.model_dump_json().encode()).hexdigest()[:24]
            financial=getattr(item,'financial',None)
            market=None if financial else MarketObservation(metric=item.metric,value=item.value,
                unit=item.unit,observed_at=item.observed_at)
            description=(f'{financial.year}년 Q{financial.quarter} {financial.basis} {financial.period} '
                f'{financial.metric} {financial.value}{financial.unit}' if financial else
                f'{market.metric} {market.value}{market.unit}; 관측 {market.observed_at.isoformat()}')
            sid='SUPPLIED-'+digest
            sources.append(Evidence(source_id=sid,company_code=item.company_code,
                kind='financial' if financial else 'disclosure',financial=financial,market=market,
                title='선행 Agent 확인 자료 · '+description,url=source.url,
                published_at=source.published_at,collected_at=datetime.now(KST),coverage='body',
                event_id=sid,provider=source.provider,
                content=description+'; 선행 작업 '+result.task_id+'; 원 출처 ID '+source.source_id))
    return sources
