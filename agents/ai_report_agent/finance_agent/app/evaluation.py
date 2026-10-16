"""검색 지표와 결정 가능한 수치 검사를 분리한다. 의미 전체의 사실성 판정기는 아니다."""
from decimal import Decimal
from .financials import compare
from .numeric_context import numbers, quantities, contexts, metric_aliases, date_spans, mask_dates, table_share_quantities
from .schemas import KST
from .numeric_context import month_spans, mask_months


def retrieval_metrics(returned_ids, relevant_ids):
    returned, relevant = set(returned_ids), set(relevant_ids)
    hits = len(returned & relevant)
    return {'recall': hits/len(relevant) if relevant else None,
            'precision': hits/len(returned) if returned else None,
            'returned': len(returned), 'relevant': len(relevant)}


def claim_diagnostics(claim, evidence, comparisons):
    """메타데이터의 임의 숫자를 근거로 삼지 않고 인용한 값·단위·명시적 기간을 대조한다."""
    cited = [d for d in evidence if d.source_id in claim.source_ids]
    allowed, candidates, allowed_dates, allowed_months = set(), [], set(), set()
    metrics = {d.financial.metric for d in evidence if d.financial} | {c.metric for c in comparisons}
    aliases = metric_aliases(metrics)
    for d in cited:
        allowed_dates.add(d.published_at.astimezone(KST).date())
        if d.event_date:
            allowed_dates.add(d.event_date)
        if d.financial:
            f = d.financial
            allowed |= {f.value, Decimal(f.year), Decimal(f.quarter)}
            candidates.append((f.value, f.unit, f.metric, f.year, f.quarter, f.basis, f.period))
        else:
            text = d.title + ' ' + d.content
            allowed_dates.update(value for _, value in date_spans(text) if value is not None)
            allowed_months.update(value for _, value in month_spans(text))
            text = mask_months(mask_dates(text))
            allowed |= numbers(text)
            for value in table_share_quantities(text):
                candidates.append((value, '%', '매출액 비중', None, None, None, None))
            for q in contexts(text, aliases):
                for metric in q['metrics'] or [None]:
                    value = q['value'] if q['direction'] is None else abs(q['value'])*q['direction']
                    candidates.append((value,q['unit'],metric,q['year'],q['quarter'],q['basis'],q['period']))
    for c in comparisons:
        if set(c.source_ids) <= set(claim.source_ids):
            for value, unit, year in [(c.current, c.unit, c.year),
                                      (c.previous, c.unit, c.year-1),
                                      (c.yoy_percent, '%', c.year)]:
                if value is not None:
                    allowed.add(value)
                    candidates.append((value, unit, c.metric, year, c.quarter, c.basis, c.period))
    complete_text = ((claim.heading+'\n') if claim.heading else '') + claim.text
    allowed_months.update((d.year,d.month) for d in allowed_dates)
    text = mask_months(mask_dates(complete_text))
    absent = numbers(text) - allowed
    mismatches = [{'quantity':match[0], 'unit':'date', 'reason':'date_not_found_in_cited_evidence'}
                  for match, value in date_spans(complete_text) if value is None or value not in allowed_dates]
    mismatches += [{'quantity':m[0], 'unit':'date', 'reason':'month_not_found_in_cited_evidence'}
                   for m, (year,month) in month_spans(complete_text)
                   if not 1 <= month <= 12 or not any(month == mm and (year is None or year == yy)
                                                     for yy,mm in allowed_months)]
    for q in contexts(text, aliases):
        value = q['value'] if q['direction'] is None else abs(q['value'])*q['direction']
        reason = None
        for metric in q['metrics'] or [None]:
            matching = [c for c in candidates if c[0] == value]
            if not matching:
                reason = 'value_or_sign_not_found'
            else:
                matching = [c for c in matching if c[1] == q['unit']]
                if not matching:
                    reason = 'unit_mismatch'
                elif metric is not None and not any(c[2] == metric for c in matching):
                    reason = 'metric_mismatch'
                else:
                    if metric is not None:
                        matching = [c for c in matching if c[2] == metric]
                    if not any(all(q[key] is None or c[pos] is None or q[key] == c[pos]
                                   for key,pos in [('year',3),('quarter',4),('basis',5),('period',6)]) for c in matching):
                        reason = 'period_or_basis_mismatch'
            if reason:
                break
        if q['value'] < 0 and q['direction'] == 1:
            reason = 'contradictory_sign_direction'
        if reason:
            mismatches.append({k:v for k,v in q.items() if k not in ('value','direction')} | {'reason':reason})
        else:
            absent.discard(q['value'])
    return {'unsupported_numbers':[str(n) for n in sorted(absent)], 'quantity_mismatches':mismatches}


def numeric_issues(claim, evidence, comparisons):
    diagnostics = claim_diagnostics(claim, evidence, comparisons)
    return {Decimal(n) for n in diagnostics['unsupported_numbers']}, [q['quantity'] for q in diagnostics['quantity_mismatches']]


def report_checks(report):
    by_id = {s.source_id: s for s in report.sources}
    claims = [*report.summary, *report.issues, *report.positives, *report.risks]
    linked = sum(bool(c.source_ids) and set(c.source_ids) <= set(by_id) for c in claims)
    unsupported, mismatches = [], []
    for c in claims:
        absent, wrong = numeric_issues(c, report.sources, report.financials)
        if absent:
            unsupported.append({'text': c.text, 'numbers': [str(n) for n in sorted(absent)]})
        if wrong:
            mismatches.append({'text': c.text, 'quantities': wrong})
    return {'claim_count': len(claims), 'source_link_coverage': linked/len(claims) if claims else None,
            'python_financials_consistent': report.financials == compare(report.sources),
            'numbers_not_found_in_cited_evidence': unsupported,
            'quantity_mismatches': mismatches,
            'limitation': '수치·단위·명시 기간 검사는 문맥·인과관계·사실성의 완전한 검증이 아님; 사람의 검토 필요'}


def remove_unsupported_numbers(draft, evidence, comparisons, audit=None):
    """위험한 수치 주장을 제외한다. 수정용 추가 LLM 호출은 하지 않는다."""
    removed = 0
    for section in ('summary', 'issues', 'positives', 'risks'):
        accepted = []
        for index, claim in enumerate(getattr(draft, section)):
            diagnostics = claim_diagnostics(claim, evidence, comparisons)
            rejected = bool(diagnostics['unsupported_numbers'] or diagnostics['quantity_mismatches'])
            if audit is not None:
                audit.append({'section':section, 'index':index, **claim.model_dump(),
                              'decision':'rejected' if rejected else 'accepted',
                              'reason_codes':list(dict.fromkeys(
                                  (['unsupported_number'] if diagnostics['unsupported_numbers'] else [])
                                  +[q['reason'] for q in diagnostics['quantity_mismatches']])), **diagnostics})
            if rejected:
                removed += 1
            else:
                accepted.append(claim)
        setattr(draft, section, accepted)
    return draft, removed
