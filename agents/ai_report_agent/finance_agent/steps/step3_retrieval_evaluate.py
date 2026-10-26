"""저장된 실자료 발췌와 고정 정답을 사용하는 오프라인 검색 평가."""
import argparse
import json
from pathlib import Path
from app.schemas import Report, Request
from app.retrieval import LocalSearch
from app.evaluation import retrieval_metrics

ROOT = Path(__file__).resolve().parents[1]


def evaluate(dataset=None, search=None):
    dataset = dataset or json.loads((ROOT / 'data/retrieval_cases.json').read_text(encoding='utf-8'))
    search = search or LocalSearch()
    reports = [Report.model_validate_json(path.read_text(encoding='utf-8')) for path in
               sorted((ROOT / 'examples/step2_live').glob('*_2026-10-06.json'))]
    # 다른 회사의 실자료도 후보에 포함하여 기업 필터를 함께 확인한다.
    corpus = [source for report in reports for source in report.sources]
    by_company = {report.company_code: report for report in reports}
    results = []
    for case in dataset['cases']:
        report = by_company[case['company_code']]
        eligible_ids = {s.source_id for s in report.sources}
        if not case['relevant_ids'] or not set(case['relevant_ids']) <= eligible_ids:
            raise ValueError('정답 출처가 해당 기업의 저장 근거에 없음')
        returned = search.search(corpus, case['query'], Request(company=report.company_code, as_of=report.as_of),
                                 report.company_code, 1000000)[:1]
        ids = [source.source_id for source in returned]
        results.append({**case, 'returned_ids': ids, **retrieval_metrics(ids, case['relevant_ids'])})
    return {'scope': dataset['scope'], 'k': 1, 'case_count': len(results), 'results': results,
            'mean_recall_at_1': sum(r['recall'] for r in results) / len(results) if results else None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=ROOT / 'outputs/retrieval_evaluation.json')
    args = parser.parse_args()
    result = evaluate()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'case_count': result['case_count'], 'mean_recall_at_1': result['mean_recall_at_1']}))


if __name__ == '__main__':
    main()
