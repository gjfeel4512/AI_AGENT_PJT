import json
from app.models import BedrockModel, BedrockDraft, Draft
from app.editorial import EditorialReview
from app.graph import run
from app.request_planner import ServiceRequest
from app.harness import Limits


def test_question_reaches_writer_revision_and_editor(monkeypatch):
    calls=[]
    class Endpoint:
        def __init__(self,schema): self.schema=schema
        def invoke(self,messages):
            calls.append(json.loads(messages[-1].content.split('\n',1)[-1]))
            if self.schema is BedrockDraft:
                parsed=BedrockDraft(summary=[],issues=[],positives=[],risks=[],watch_items=[])
            else:
                parsed=EditorialReview(evidence=3,causality=3,business_specificity=3,uncertainty=3,usefulness=3,claims=[],overall='질문 확인')
            return {'parsed':parsed,'raw':None}
    monkeypatch.setattr('app.models.bedrock_structured_model',lambda schema=BedrockDraft:Endpoint(schema))
    model=BedrockModel()
    question='실적 개선과 설비투자 부담을 비교하고 판단 한계를 설명해 주세요.'
    indicators=[{'metric':'영업이익률','value':'10.00','status':'confirmed'}]
    model.set_research_context({'user_question':question,'verified_indicators':indicators})
    d=model.write([],[])
    model.review(d,[],[])
    model.revise(d,[],[],{})
    model.review(d,[],[],stage='final')
    assert len(calls)==4
    assert all(c['user_question']==question for c in calls)
    assert all(c['verified_indicators']==indicators for c in calls)


def test_graph_preserves_question_in_research_context(tmp_path):
    from app.models import MockModel
    class Capture(MockModel):
        def set_research_context(self,context): self.context=context
    model=Capture()
    question='실적과 위험 요인을 비교해 주세요.'
    run(ServiceRequest(company='900001',as_of='2026-10-06',prompt=question),tmp_path,model=model,limits=Limits())
    assert model.context['user_question']==question

import pytest

@pytest.mark.parametrize('name',['sk하이닉스','sk 하이닉스','SK  하이닉스','SK\t하이닉스','SK 하 이 닉 스'])
def test_company_spacing_is_accepted_without_changing_original_question(name):
    from app.request_planner import plan
    prompt=name+' 리포트 작성해주세요'
    result=plan(ServiceRequest(company='000660',as_of='2026-10-23',prompt=prompt))
    assert result.company=='000660' and result.prompt==prompt and result.focus==[]


def test_spaced_company_input_and_explicit_scope_remain_valid():
    from app.request_planner import plan
    result=plan(ServiceRequest(company='SK 하이닉스',as_of='2026-10-23',
                               prompt='sk 하이닉스 실적만 리포트 작성해주세요'))
    assert result.company=='000660' and result.focus==['financials']


@pytest.mark.parametrize('prompt',['삼성 전자 리포트 작성해주세요','sk 하이닉스와 삼성 전자 리포트 작성해주세요'])
def test_spacing_does_not_disable_mismatched_or_multiple_company_checks(prompt):
    from app.request_planner import plan
    with pytest.raises(ValueError,match='한 기업'):
        plan(ServiceRequest(company='000660',as_of='2026-10-23',prompt=prompt))
