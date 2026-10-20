import json
from types import SimpleNamespace
import pytest
from app.models import BedrockModel, parse_saved_draft_tool
from app.paid_execution import RecordedPaidModel


def arguments():
    return dict(summary=[dict(text='확인된 사실',kind='fact',source_ids=['source'])],
                issues=[],positives=[],risks=[],watch_items=[])


def test_serialized_arrays_preserve_original_claims():
    original=arguments()
    parsed=parse_saved_draft_tool({k:json.dumps(v,ensure_ascii=False) for k,v in original.items()})
    assert parsed.model_dump()==original


@pytest.mark.parametrize('bad',[{'summary':'[] trailing'}, {'summary':[{'text':'no source'}]}, {'unknown':[]}])
def test_ambiguous_or_invalid_drafts_are_not_repaired(bad):
    with pytest.raises(ValueError):parse_saved_draft_tool({**arguments(),**bad})


def model_with(response):
    model=BedrockModel.__new__(BedrockModel)
    model.structured=SimpleNamespace(invoke=lambda messages:response)
    model.tokens=None;model.attempts=0;model.focus=[];model.research_context={}
    return model


def test_saved_raw_tool_is_repaired_without_another_call():
    raw=SimpleNamespace(tool_calls=[dict(name='BedrockDraft',args={k:json.dumps(v) for k,v in arguments().items()})],
                        usage_metadata={'input_tokens':10,'output_tokens':20,'total_tokens':30})
    model=model_with(dict(raw=raw,parsed=None,parsing_error=ValueError('parse')))
    draft=model.write([],[])
    assert draft.summary[0].source_ids==['source'] and model.attempts==1
    assert model.draft_diagnostic['serialization_repaired']


def test_revision_failure_records_response_and_error(tmp_path):
    raw=SimpleNamespace(tool_calls=[dict(name='BedrockDraft',args={**arguments(),'summary':[{'text':'missing source'}]})],
                        usage_metadata={'input_tokens':10,'output_tokens':20,'total_tokens':30})
    model=model_with(dict(raw=raw,parsed=None,parsing_error=ValueError('parse')))
    wrapper=RecordedPaidModel(model,tmp_path)
    (tmp_path/'paid.json').write_text(json.dumps({'paid_llm_calls':1}),encoding='utf-8')
    with pytest.raises(ValueError):wrapper.revise(__import__("app.models",fromlist=["Draft"]).Draft(),[],[],{})
    diagnostic=json.loads((tmp_path/'diagnostic_revision.json').read_text(encoding='utf-8'))
    assert diagnostic['tool_calls']==raw.tool_calls
    assert diagnostic['validation_errors'] and model.attempts==1


def test_revision_context_uses_writer_schema():
    from app.models import Draft
    from app.schemas import Claim,Reasoning
    point=Claim(text='근거',heading='사업 조건',kind='interpretation',source_ids=['source'],
                reasoning=Reasoning(basis='확인된 근거',impact='조건부 영향',counterpoint='한계',condition='확인 조건'))
    draft=Draft(positives=[point])
    model=BedrockModel.__new__(BedrockModel)
    seen=[]
    def write(*args):
        seen.append(model.editorial_feedback['previous_draft'])
        return draft
    model.write=write
    model.revise(draft,[],[],{})
    assert seen[0]['positives'][0]['basis']=='확인된 근거'
    assert 'reasoning' not in seen[0]['positives'][0]
    assert seen[0]['positives'][0]['title']=='사업 조건'
    assert model.editorial_feedback is None


def test_empty_section_feedback_preserved_without_inventing_claims():
    from app.models import Draft
    from app.editorial import parse_saved_review_tool
    args=dict(evidence=2,causality=2,business_specificity=2,uncertainty=3,usefulness=1,overall='보완 필요',
              claims=[dict(section='positives',index=-1,verdict='revise',problem='분석 없음',instruction='근거로 보완')])
    review=parse_saved_review_tool(args,draft=Draft())
    assert review.claims == []
    assert '분석 없음' in review.overall and '근거로 보완' in review.overall
    assert review.decision(Draft())['status']=='needs_revision'
    args['claims'][0]['verdict']='supported'
    with pytest.raises(ValueError):parse_saved_review_tool(args,draft=Draft())
