"""삼성SDI 실제 자료 사전 검사와 명시적 1회 Bedrock 검증. 원본 오류/키 출력 금지."""
import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / '.deps'), str(ROOT)]

from app.settings import load_project_env
from app.schemas import Request, Evidence
from app.business_research import build_dossier
from app.live_provider import LiveProvider
from app.models import BedrockModel
from app.paid_execution import RecordedPaidModel
from app.graph import run
from app.harness import Limits


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--paid', action='store_true')
    parser.add_argument('--as-of', default='2026-10-08')
    parser.add_argument('--iteration', default='')
    parser.add_argument('--feedback-from', default='')
    args = parser.parse_args()
    load_project_env()
    out = ROOT / 'outputs' / ('sdi_validation_' + args.as_of.replace('-', ''))
    snapshot = out / 'collection.json'
    if args.iteration:
        if not args.iteration.isalnum():
            raise ValueError('검증 회차는 영문 숫자만 사용')
        out = out / args.iteration
    out.mkdir(parents=True, exist_ok=True)
    req = Request(company='006400', as_of=args.as_of)
    provider = LiveProvider()
    provider.prepare_analysis()
    if not args.paid:
        company = provider.identify(req.company)
        docs, errors = [], []
        for kind in ('news', 'disclosure', 'financial'):
            try:
                docs += provider.fetch(kind, req, company['code'])
            except (ValueError, OSError) as error:
                errors.append({'kind':kind, 'error_class':type(error).__name__})
        snapshot.write_text(json.dumps({'company':company, 'documents':[d.model_dump(mode='json') for d in docs],
                                        'errors':errors}, ensure_ascii=False, indent=2), encoding='utf-8')
        dossier = build_dossier(docs, req, company['code'])
        check = dict(company=company, counts={kind:sum(d.kind==kind for d in docs)
                    for kind in ('news','disclosure','financial')}, errors=errors,
                    http_calls=provider.transport.calls, dossier=dossier)
        (out/'preflight.json').write_text(json.dumps(check, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(check, ensure_ascii=False, indent=2))
        return
    saved = json.loads(snapshot.read_text(encoding='utf-8'))
    docs = [Evidence.model_validate(d) for d in saved['documents']]
    dossier = build_dossier(docs, req, saved['company']['code'])
    if not dossier['areas'] or not any(d.financial for d in docs):
        raise ValueError('공식 사업 근거와 재무자료 사전 검사 실패')
    provider.company = saved['company']

    class SnapshotProvider:
        transport = provider.transport
        def identify(self, query): return saved['company']
        def prepare_analysis(self): pass
        def fetch(self, kind, request, code, target='latest'):
            if kind == 'financial' and target == 'previous_year':
                key = (code,request.as_of)
                financials = [d for d in docs if d.financial]
                provider.dart.financial_cache[key] = financials
                provider.dart.financial_year[key] = max(d.financial.year for d in financials)
                return provider.fetch(kind,request,code,target)
            return [d for d in docs if d.kind == kind]
        def search_news(self, request, code, query):
            return provider.search_news(request, code, query)
        @property
        def warnings(self): return provider.warnings + ['수집 스냅샷으로 검증; 수집 시점은 출처의 collected_at 참조']

    # paid.json은 호출 전에 생성한다. 실패를 포함해 동일 검증 폴더에서 재호출하지 않는다.
    model = RecordedPaidModel(BedrockModel(), out)
    if args.feedback_from:
        if not args.feedback_from.isalnum():
            raise ValueError('검토 회차는 영문 숫자만 사용')
        prior_dir = snapshot.parent / args.feedback_from
        prior_review = json.loads(next(prior_dir.glob('*claim_review*json')).read_text(encoding='utf-8'))
        model.model.editorial_feedback = {
            'review':prior_review['editorial']['history'][-1],
            'previous_draft':prior_review.get('editorial_revision_raw',prior_review['draft_before_numeric_filter'])}
    start = time.monotonic()
    try:
        result = run(req, out, provider=SnapshotProvider(), model=model, mode='live',
                     limits=Limits(llm_calls=4, tool_calls=12, documents=40,
                                   evidence_chars=24000, seconds=300))
        report = result['report']
        status = dict(status='completed', counts={s:len(getattr(report,s)) for s in ('summary','issues','positives','risks')},
                      editorial=report.editorial,
                      execution=report.execution.model_dump(mode='json'), paths=result['paths'],
                      review_path=result['review_path'])
    except Exception as error:
        status = dict(status='failed', error_class=type(error).__name__,
                      error_code=getattr(error,'code',None), elapsed_seconds=round(time.monotonic()-start,2))
    (out/'validation.json').write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k:v for k,v in status.items() if k!='editorial'}, ensure_ascii=False, indent=2))
    if status.get('editorial'):
        print('editorial_status='+status['editorial']['status'])


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(json.dumps({'status':'blocked', 'error_class':type(error).__name__}, ensure_ascii=False))
        sys.exit(1)
