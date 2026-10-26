"""마스터가 준비된 뒤, LLM/통신 없이 단일 시세 API 선택·출력 커버리지를 확인한다."""
import argparse
from datetime import datetime
import json
from pathlib import Path

from ontology import load
from api_models import ApiTask as Task
from quote_models import QuoteRequest
from quote_tools import prepare_quote


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--entity',default='',help='master/stocks.csv의 종목명 또는 별칭')
    parser.add_argument('--product',choices=['stock','etf'],default='stock')
    parser.add_argument('--kind',choices=['current','expected','orderbook','member'],default='current')
    parser.add_argument('--fields',nargs='+',help='현재가 시가 고가 저가 또는 price open high low 등')
    parser.add_argument('--venue',choices=['AUTO','KRX','NXT','INTEGRATED'],default='AUTO')
    parser.add_argument('--now',help='검증용 시간대 포함 ISO 시각. 생략하면 실제 서울 시각')
    args=parser.parse_args()
    onto=load(Path(__file__).resolve().parent)
    values={'product':args.product,'price_kind':args.kind,'venue':args.venue}
    if args.fields:
        aliases={alias.casefold():key for key,words in onto.quote_policy['field_aliases'].items() for alias in words}
        values['requested_fields']=[aliases.get(f.casefold(),f) for f in args.fields]
    quote=QuoteRequest(**values)
    task=Task(id='quote_demo',question='직접 지정한 분류·출력 조건',agent='market',entity=args.entity,
        target='stock',provides={'current':'price','expected':'expected_price','orderbook':'orderbook','member':'member_flow'}[args.kind],
        period={'kind':'realtime','text':'현재'},quote=quote)
    result=prepare_quote(task,onto,now=datetime.fromisoformat(args.now) if args.now else None)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
