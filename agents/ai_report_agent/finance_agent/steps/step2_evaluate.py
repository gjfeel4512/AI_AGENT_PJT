"""저장된 리포트의 기계적 품질 검사. --sanitize는 새 수치 주장만 제외하며 LLM을 부르지 않는다."""
import argparse
import json
from pathlib import Path
from app.schemas import Report
from app.models import Draft
from app.evaluation import report_checks, remove_unsupported_numbers
from app.output import save

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    parser.add_argument('--sanitize',action='store_true')
    parser.add_argument('--output',type=Path,default=Path('outputs/evaluation.json'))
    args=parser.parse_args()
    results=[]
    for path in sorted(args.directory.glob('*_????-??-??.json')):
        if path.name.endswith('.failed.json'):
            continue
        report=Report.model_validate_json(path.read_text(encoding='utf-8'))
        removed=0
        if args.sanitize:
            draft=Draft(summary=report.summary,issues=report.issues,positives=report.positives,
                        risks=report.risks,watch_items=report.watch_items)
            draft,removed=remove_unsupported_numbers(draft,report.sources,report.financials)
            for section in ('summary','issues','positives','risks'):
                setattr(report,section,getattr(draft,section))
            if report.analysis_status:
                for section in ('positives','risks'):
                    if not getattr(report,section) and getattr(report.analysis_status,section)=='supported':
                        setattr(report.analysis_status,section,'filtered_out')
            if removed:
                report.uncertainties.append(f'모델 초안에서 근거/계산에 없는 수치가 포함된 주장 {removed}건 제외; 추가 LLM 호출 없음')
            report.uncertainties=list(dict.fromkeys(report.uncertainties))
            save(report,path.parent)
        results.append({'company_code':report.company_code,'file':path.name,
                        'removed_claims':removed,**report_checks(report)})
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(results,ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
