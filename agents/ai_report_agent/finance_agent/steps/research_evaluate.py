"""오프라인 요청별 검색/판단 보류 평가와 팀 공유용 결과 생성."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from app.graph import run
from app.models import MockModel
from app.request_planner import ServiceRequest, plan, FocusedModel
from app.providers import SampleProvider

ROOT=Path(__file__).resolve().parents[1]


def evaluate(dataset=None, directory=None):
    dataset=dataset if dataset is not None else json.loads((ROOT/'data/research_cases.json').read_text(encoding='utf-8'))
    if not dataset['cases']:
        raise ValueError('검색 평가 사례가 없음')
    if directory is None:
        with TemporaryDirectory() as temporary:
            return evaluate(dataset,Path(temporary))
    provider=SampleProvider()
    known={d.source_id for d in provider.documents if not d.financial}
    results=[]
    for case in dataset['cases']:
        if not set(case['nonfinancial_ids'])<=known:
            raise ValueError('검색 정답 출처가 합성 근거에 없음')
        request=plan(ServiceRequest(company='데모전자',as_of='2026-10-06',prompt=case['prompt']))
        result=run(request,Path(directory)/case['id'],model=FocusedModel(MockModel(),request.focus))
        report=result['report']
        actual=sorted(d.source_id for d in report.sources if not d.financial)
        review=report.retrieval
        expected=set(case['nonfinancial_ids'])
        hits=len(set(actual)&expected)
        precision=hits/len(actual) if actual else (1 if not expected else 0)
        recall=hits/len(expected) if expected else (1 if not actual else 0)
        passed=(actual==sorted(expected) and review.topics==case['topics'] and
                review.unanswered_topics==case['unanswered'] and review.status==case['status'] and
                review.rounds<=review.max_rounds)
        results.append({**case,'passed':passed,'actual_ids':actual,'actual_status':review.status,
                        'actual_unanswered':review.unanswered_topics,'precision':precision,'recall':recall,
                        'rounds':review.rounds,'paid_calls':report.execution.paid_llm_calls,
                        'http_calls':report.execution.http_calls,'report_paths':result['paths'],
                        'review_path':result['review_path']})
    return {'scope':dataset['scope'],'case_count':len(results),'passed':sum(r['passed'] for r in results),
            'mean_precision':sum(r['precision'] for r in results)/len(results),
            'mean_recall':sum(r['recall'] for r in results)/len(results),
            'paid_calls':sum(r['paid_calls'] for r in results),'http_calls':sum(r['http_calls'] for r in results),
            'results':results}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=ROOT/'outputs/research_upgrade_20261007')
    args=parser.parse_args()
    result=evaluate(directory=args.output)
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'evaluation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='results'},ensure_ascii=False))
    if result['passed']!=result['case_count']:
        raise SystemExit(1)


if __name__=='__main__':
    main()
