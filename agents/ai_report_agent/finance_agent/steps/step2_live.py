"""実데이터 또는 공식 보도자료 실행. 유료 모델은 명시적으로만 선택한다."""
import argparse
from datetime import datetime
import json
from pathlib import Path
from app.settings import load_project_env, required
from app.schemas import Request, KST
from app.harness import Limits
from app.graph import run
from app.models import TemplateModel, BedrockModel, check_bedrock_model
from app.retrieval import LocalSearch

def main():
    load_project_env()
    parser = argparse.ArgumentParser(description='2단계 기업 분석')
    parser.add_argument('--company', default='005930')
    parser.add_argument('--as-of', default=datetime.now(KST).date().isoformat())
    parser.add_argument('--news-days',type=int,default=7)
    parser.add_argument('--disclosure-days',type=int,default=90)
    parser.add_argument('--mode',choices=['live','public'],default='live')
    parser.add_argument('--search',choices=['local','pgvector'],default='local')
    parser.add_argument('--model',choices=['template','bedrock'],default='template')
    parser.add_argument('--init-db',action='store_true')
    parser.add_argument('--output',type=Path,default=Path('outputs/step2'))
    args = parser.parse_args()
    model = None
    try:
        req = Request(company=args.company,as_of=args.as_of,news_days=args.news_days,disclosure_days=args.disclosure_days)
        if args.mode=='public':
            from app.public_provider import PublicProvider
            provider = PublicProvider()
        else:
            from app.live_provider import LiveProvider
            provider = LiveProvider()
        search = LocalSearch()
        if args.search=='pgvector':
            from app.vector_search import PgVectorSearch
            search = PgVectorSearch(required('FINANCE_DATABASE_URL'))
            if args.init_db:
                search.initialize()
        model = TemplateModel()
        if args.model=='bedrock':
            check_bedrock_model()
            model = BedrockModel()
        limits = Limits.from_env(writer=args.model)
        if args.model == 'bedrock':
            limits.llm_calls = min(limits.llm_calls, 4)
        result = run(req,args.output,provider=provider,search=search,model=model,mode=args.mode,limits=limits)
        for path in result['paths']:
            print(path)
        print(json.dumps(result['report'].execution.model_dump(),ensure_ascii=False))
    except (RuntimeError,ValueError,OSError) as error:
        # SDK/DB 원본 예외에 포함될 수 있는 비밀을 출력하지 않는다.
        args.output.mkdir(parents=True,exist_ok=True)
        status={'status':'failed','company':args.company,'as_of':args.as_of,'mode':args.mode,
                'error_class':type(error).__name__,'paid_llm_attempts':getattr(model,'attempts',0),
                'error_code':getattr(error,'code',None),
                'tokens':getattr(model,'tokens',None),
                'note':'실패 원본 예외/URL/인증값은 저장하지 않음. 자동 재시도 없음.'}
        safe_company=''.join(c for c in args.company if c.isalnum())[:30]
        (args.output/f'{safe_company}_{args.as_of}.failed.json').write_text(json.dumps(status,ensure_ascii=False,indent=2),encoding='utf-8')
        parser.exit(1,f'2단계 실행 실패: {type(error).__name__}. 설정/연결/응답을 확인하세요. 자격증명은 출력하지 않았습니다.\n')

if __name__=='__main__':
    main()
