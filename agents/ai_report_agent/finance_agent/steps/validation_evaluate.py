"""고정 정답의 잘못된 주장 탐지와 정상 주장 과잉 제외를 함께 평가. 네트워크 호출 없음."""
import argparse
import json
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from app.evaluation import claim_diagnostics
from app.providers import SampleProvider
from app.schemas import Claim, Report
from app.financials import compare
from app.request_planner import ServiceRequest, plan

ROOT = Path(__file__).resolve().parents[1]


def evaluate(dataset=None):
    dataset = deepcopy(dataset) if dataset is not None else json.loads((ROOT/'data/validation_cases.json').read_text(encoding='utf-8'))
    fixtures = {}
    for name in ('sample','negative','news_amount'):
        docs = SampleProvider().documents
        if name == 'negative':
            next(d for d in docs if d.source_id=='F2026R').financial.value=Decimal('-1200')
        if name == 'news_amount':
            next(d for d in docs if d.source_id=='N1').content='계약 금액은 1200억원이다.'
        fixtures[name] = (docs, compare(docs))
    numeric = []

    def check(case, docs, comparisons):
        ids = {d.source_id for d in docs}
        if not case['source_ids'] or not set(case['source_ids']) <= ids:
            raise ValueError('평가 정답 출처가 근거에 없음')
        if type(case['accept']) is not bool:
            raise ValueError('평가 정답은 bool이어야 함')
        claim = Claim(text=case['text'],kind='fact',source_ids=case['source_ids'])
        diagnostics = claim_diagnostics(claim, docs, comparisons)
        accepted = not diagnostics['unsupported_numbers'] and not diagnostics['quantity_mismatches']
        numeric.append({**case,'actual_accept':accepted,'passed':accepted==case['accept'], **diagnostics})

    for case in dataset['numeric_cases']:
        check(case, *fixtures[case.get('fixture','sample')])
    for saved in dataset['saved_valid_claims']:
        path = (ROOT/saved['report']).resolve()
        if not path.is_relative_to(ROOT/'examples'):
            raise ValueError('평가 저장 보고서는 examples 아래여야 함')
        report = Report.model_validate_json(path.read_text(encoding='utf-8'))
        for index in saved['indices']:
            claim = getattr(report,saved['section'])[index]
            check({'id':f'{report.company_code}-{saved["section"]}-{index}',
                   'text':claim.text,'source_ids':claim.source_ids,'accept':True,'fixture':'saved_live'},
                  report.sources, report.financials)
    planner = []
    for case in dataset['planner_cases']:
        try:
            request = plan(ServiceRequest(company='삼성전자',as_of='2026-10-07',
                                          prompt=case['prompt'],focus=case.get('checked',[])))
            actual = request.focus
            passed = not case.get('reject',False) and actual==case['focus']
            planner.append({**case,'passed':passed,'actual_focus':actual,'rejected':False})
        except ValueError as error:
            planner.append({**case,'passed':case.get('reject',False),'rejected':True,'reason':str(error)})
    valid = [x for x in numeric if x['accept']]
    invalid = [x for x in numeric if not x['accept']]
    if not valid or not invalid or not planner:
        raise ValueError('평가에는 정상·오류 수치 사례와 요청 사례가 모두 필요함')
    failures = [x for x in [*numeric,*planner] if not x['passed']]
    return {'scope':dataset['scope'],'paid_calls':0,'external_http_calls':0,
            'numeric_case_count':len(numeric),'valid_claim_count':len(valid),'invalid_claim_count':len(invalid),
            'valid_claim_retention':sum(x['actual_accept'] for x in valid)/len(valid),
            'false_rejection_count':sum(not x['actual_accept'] for x in valid),
            'invalid_claim_detection':sum(not x['actual_accept'] for x in invalid)/len(invalid),
            'missed_invalid_count':sum(x['actual_accept'] for x in invalid),
            'planner_case_count':len(planner),'planner_passed':sum(x['passed'] for x in planner),
            'failure_count':len(failures),'failures':failures,'numeric_results':numeric,'planner_results':planner}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=ROOT/'outputs/validation_evaluation.json')
    args = parser.parse_args()
    result = evaluate()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('numeric_results','planner_results')},ensure_ascii=False))
    if result['failure_count']:
        raise SystemExit(1)


if __name__=='__main__':
    main()
