"""금액 단위·연결/별도·기간을 일치시킨 Python 계산."""
from decimal import Decimal
from .schemas import Comparison

def compare(documents):
    rows = [d for d in documents if d.financial]
    if not rows:
        return []
    # 같은 기간의 정정 자료는 가장 늦게 공개된 버전만 계산한다.
    versions = {}
    for d in sorted(rows, key=lambda x: x.published_at):
        f = d.financial
        key = (f.metric, f.unit, f.basis, f.year, f.quarter, f.period)
        versions[key] = d
    rows = list(versions.values())
    latest_period = max((d.financial.year, d.financial.quarter) for d in rows)
    result = []
    for d in rows:
        f = d.financial
        if (f.year, f.quarter) != latest_period:
            continue
        candidates = [p for p in rows if p.financial.year == f.year - 1
                      and all(getattr(p.financial, k) == getattr(f, k)
                              for k in ('metric', 'unit', 'basis', 'quarter', 'period'))]
        p = max(candidates, key=lambda x: x.published_at) if candidates else None
        previous = p.financial.value if p else None
        rate = None if previous in (None, 0) else ((f.value - previous) / abs(previous) * 100).quantize(Decimal('0.01'))
        note = ('비교 자료 부족 또는 단위·기간 불일치' if p is None else
                '전년 값 0: 증감률 계산 불가' if previous == 0 else
                'Python 계산: (당기-전년)/abs(전년)*100')
        result.append(Comparison(metric=f.metric, current=f.value, previous=previous,
            yoy_percent=rate, unit=f.unit, basis=f.basis, period=f.period, year=f.year,
            quarter=f.quarter, source_ids=[d.source_id] + ([p.source_id] if p else []), note=note))
    return result
