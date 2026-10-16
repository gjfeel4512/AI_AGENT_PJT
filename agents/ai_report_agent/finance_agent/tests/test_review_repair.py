import pytest
from app.editorial import parse_saved_review_tool

def test_review_serialization_repair_preserves_verdict():
    args=dict(evidence=2,causality=2,business_specificity=2,uncertainty=3,usefulness=2,
              claims='[{"section":"summary","index":0,"verdict":"remove","problem":"근거 없음","instruction":"삭제"}]</claims>\n<parameter name="overall">검토 미통과</overall>\n</invoke>\n')
    review=parse_saved_review_tool(args)
    assert review.claims[0].verdict=='remove' and review.overall=='검토 미통과'
    assert review.evidence==2

@pytest.mark.parametrize('tail',['garbage','</claims><parameter name="overall">불완전','</claims><parameter name="overall">평가</overall></invoke>extra'])
def test_review_repair_rejects_ambiguous_tail(tail):
    with pytest.raises(ValueError):
        parse_saved_review_tool(dict(evidence=3,causality=3,business_specificity=3,uncertainty=3,usefulness=3,claims='[]'+tail))
