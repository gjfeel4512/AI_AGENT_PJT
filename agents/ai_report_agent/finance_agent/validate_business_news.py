"""공식 사업 본문→사업별 뉴스 실자료 검사. --paid만 실제 Bedrock 호출."""
import argparse
import json
import sys
from pathlib import Path
sys.path[:0]=[str(Path(__file__).parent/'.deps'),str(Path(__file__).parent)]
from app.settings import load_project_env
from app.schemas import Evidence,Request
from app.business_research import build_dossier


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--company',default='005930')
    p.add_argument('--as-of',default='2026-10-12')
    p.add_argument('--paid',action='store_true')
    args=p.parse_args()
    if not args.company.isdigit():raise ValueError('종목코드 필요')
    req=Request(company=args.company,as_of=args.as_of)
    out=Path('outputs')/('business_news_'+args.company+'_'+args.as_of)
    out.mkdir(parents=True,exist_ok=True)
    snapshot=out/'collection.json'
    load_project_env()
    if not args.paid:
        if (out/'bedrock'/'paid.json').exists():
            raise ValueError('유료 검증의 수집 스냅샷은 덮어쓰지 않습니다')
        from app.live_provider import LiveProvider
        provider=LiveProvider();provider.prepare_analysis()
        company=provider.identify(req.company)
        docs=provider.fetch('disclosure',req,company['code'])
        docs+=provider.fetch('financial',req,company['code'])
        docs+=provider.fetch('financial',req,company['code'],'previous_year')
        docs+=provider.research_news(req,company['code'],docs)
        data={'company':company,'documents':[d.model_dump(mode='json') for d in docs],
              'news_searches':provider.business_news_audit,'warnings':provider.warnings,
              'http_calls':provider.transport.calls}
        snapshot.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({'areas':[a['label'] for a in build_dossier(docs,req,company['code'])['areas']],
            'searches':provider.business_news_audit,'news_count':sum(d.kind=='news' for d in docs),
            'http_calls':provider.transport.calls,'warnings':provider.warnings},ensure_ascii=False,indent=2))
        return
    data=json.loads(snapshot.read_text(encoding='utf-8'))
    docs=[Evidence.model_validate(d) for d in data['documents']]
    if not build_dossier(docs,req,args.company)['areas']:
        raise ValueError('공식 사업 본문 미확보; 유료 생성 중단')
    from app.graph import run
    from app.models import BedrockModel
    from app.paid_execution import RecordedPaidModel
    from app.harness import Limits
    class Collected:
        business_news_audit=data['news_searches']
        business_queries=[s['query'] for s in data['news_searches']]
        warnings=data['warnings']+['저장한 사업별 수집 스냅샷 사용; 새 자료 조회 아님']
        def identify(self,q):return data['company']
        def fetch(self,kind,request,code,target='latest'):
            return [d for d in docs if d.kind==kind and (not d.financial or
                (d.financial.year==max(x.financial.year for x in docs if x.financial)-(target=='previous_year')))]
    (out/'bedrock').mkdir(exist_ok=True)
    result=run(req,out/'bedrock',provider=Collected(),model=RecordedPaidModel(BedrockModel(),out/'bedrock'),
               mode='live',limits=Limits.from_env(writer='bedrock'))
    report=result['report']
    print(json.dumps({'editorial_status':report.editorial['status'],
        'counts':{s:len(getattr(report,s)) for s in ('summary','issues','positives','risks')},
        'paths':result['paths'],'execution':report.execution.model_dump(mode='json')},ensure_ascii=False,indent=2))


if __name__=='__main__':
    try:main()
    except Exception as error:
        print(json.dumps({'status':'failed','error_class':type(error).__name__}))
        sys.exit(1)
