"""해석 미실행·근거 부족·검증 제외를 혼동하지 않는 동작 검증."""
import pytest
from pydantic import ValidationError
from app.graph import run
from app.schemas import Request, Claim, Report
from app.models import Draft, TemplateModel, safe_bedrock_error
from app.output import markdown

def request():
    return Request(company='데모전자',as_of='2026-10-06')

def test_template_explicitly_not_run(tmp_path):
    report=run(request(),tmp_path,model=TemplateModel())['report']
    assert report.analysis_status.positives=='not_run'
    assert report.analysis_status.risks=='not_run'
    text=markdown(report)
    assert text.count('LLM 해석 미실행')==2
    assert report.execution.paid_llm_calls==0

def test_analysed_but_no_evidence(tmp_path):
    class Empty:
        def write(self,*args):return Draft()
    report=run(request(),tmp_path,model=Empty())['report']
    assert report.analysis_status.positives=='insufficient_evidence'
    assert '확보한 근거에서 이 요인을 뒷받침하지 못했습니다' in markdown(report)

def test_filtered_out_distinct_from_missing(tmp_path):
    class BadNumber:
        def write(self,evidence,*args):
            return Draft(risks=[Claim(text='미확인 손실 987654321억원',kind='interpretation',source_ids=[evidence[0].source_id])])
    report=run(request(),tmp_path,model=BadNumber())['report']
    assert report.analysis_status.risks=='filtered_out'
    assert '검증에서 제외' in markdown(report)
    assert report.execution.llm_calls==1

def test_status_and_claim_mismatch_rejected(tmp_path):
    report=run(request(),tmp_path)['report'].model_dump(mode='json')
    report['analysis_status']['positives']='not_run'
    with pytest.raises(ValidationError,match='불일치'):
        Report.model_validate(report)

def test_safe_error_classification_hides_secret():
    ReadTimeoutError=type('ReadTimeoutError',(Exception,),{})
    assert safe_bedrock_error(ReadTimeoutError('SECRET'))=='timeout'
    class ClientError(Exception):
        response={'Error':{'Code':'ThrottlingException','Message':'SECRET'}}
    assert safe_bedrock_error(ClientError())=='ThrottlingException'
    assert safe_bedrock_error(Exception('SECRET'))=='unknown'
