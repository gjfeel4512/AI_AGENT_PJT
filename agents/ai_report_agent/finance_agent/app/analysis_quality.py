"""분석 형식의 최소 요건. 인과관계의 참/거짓을 판정하는 의미 검증기는 아니다."""
from .research import _tokens


def review_analysis(draft, evidence, require_quotes=False):
    by_id = {d.source_id:d for d in evidence}
    decisions = []
    for section in ('positives', 'risks'):
        accepted = []
        for index, claim in enumerate(getattr(draft, section)):
            reasons = []
            if claim.kind != 'interpretation' or claim.reasoning is None:
                reasons.append('analysis_chain_missing')
            else:
                r = claim.reasoning
                if any(len(value.strip()) < 20 for value in (r.basis, r.impact, r.counterpoint, r.condition)):
                    reasons.append('analysis_component_too_short')
                sources = [by_id[sid] for sid in claim.source_ids if sid in by_id and by_id[sid].coverage != 'title']
                if not sources:
                    reasons.append('no_readable_cited_evidence')
                elif len(_tokens(r.basis) & _tokens(' '.join(d.title+' '+d.content for d in sources))) < 3:
                    reasons.append('premise_reference_not_located')
                if require_quotes and (not r.evidence_quote or not any(r.evidence_quote in d.content for d in sources)):
                    reasons.append('verbatim_evidence_quote_missing')
                if r.basis.strip() == r.impact.strip():
                    reasons.append('financial_restatement')
            decisions.append({'section':section, 'index':index, 'text':claim.text,
                              'decision':'rejected' if reasons else 'accepted', 'reason_codes':reasons})
            if not reasons:
                accepted.append(claim)
        setattr(draft, section, accepted)
    primary = {d.source_id for d in evidence if d.kind == 'disclosure' and d.coverage == 'body'
               and any(word in d.title for word in ('사업보고서','반기보고서','분기보고서'))}
    if primary and require_quotes:
        for section in ('positives','risks'):
            points = getattr(draft, section)
            if points and not any(primary & set(c.source_ids) for c in points):
                decisions.append({'section':section,'decision':'rejected','reason_codes':['primary_business_analysis_missing']})
                setattr(draft, section, [])
    return decisions
