"""python -m steps.step1_mock --company 데모전자 --as-of 2026-10-06"""
import argparse
from pathlib import Path
from app.graph import run
from app.schemas import Request

def main():
    parser = argparse.ArgumentParser(description='데모·합성 데이터 기업 분석')
    parser.add_argument('--company', default='데모전자')
    parser.add_argument('--as-of', default='2026-10-06')
    parser.add_argument('--news-days', type=int, default=7)
    parser.add_argument('--disclosure-days', type=int, default=90)
    parser.add_argument('--output', type=Path, default=Path('outputs'))
    parser.add_argument('--mode', choices=['mock', 'live'], default='mock')
    args = parser.parse_args()
    if args.mode == 'live':
        parser.error('1단계 live 연결 미구현: 데이터/모델 제공자를 연결한 후 사용하세요. API 호출하지 않음')
    try:
        result = run(Request(company=args.company, as_of=args.as_of, news_days=args.news_days,
                             disclosure_days=args.disclosure_days), args.output)
    except (RuntimeError, ValueError, OSError) as e:
        parser.exit(1, f'실행 실패: {e}\n')
    for path in result['paths']:
        print(path)
    e = result['report'].execution
    print(f'mock 성공: 도구 {e.tool_calls}회, 가짜 모델 {e.llm_calls}회, 유료 LLM 0회')

if __name__ == '__main__':
    main()
