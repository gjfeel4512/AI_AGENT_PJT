"""정상 주장 보존/잘못된 주장 제외와 실행별 사유 기록을 무료로 재현한다."""
import argparse
import json
from pathlib import Path
from app.graph import run
from app.schemas import Request, Claim
from app.models import Draft

ROOT = Path(__file__).resolve().parents[1]


class DemoDraft:
    def write(self,*args):
        return Draft(summary=[
            Claim(text='1200억원의 매출액입니다.',kind='fact',source_ids=['F2026R']),
            Claim(text='1200억원의 영업이익입니다.',kind='fact',source_ids=['F2026R']),
            Claim(text='매출액은 1200%입니다.',kind='fact',source_ids=['F2026R'])])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=ROOT/'outputs/validation_upgrade_20261007/demo')
    args = parser.parse_args()
    result = run(Request(company='데모전자',as_of='2026-10-06'),args.output,model=DemoDraft())
    summary = {'label':'합성 데이터의 무료 검증 예제', 'paid_calls':result['report'].execution.paid_llm_calls,
               'http_calls':result['report'].execution.http_calls, 'report_paths':result['paths'],
               'review_path':result['review_path'], 'retained_summary_count':len(result['report'].summary)}
    (args.output/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))


if __name__=='__main__':
    main()
