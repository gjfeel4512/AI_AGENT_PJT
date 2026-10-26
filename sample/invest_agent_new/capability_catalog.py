"""ontology에서 생성하는 지원 범위 도구. 후보의 존재와 실행 완료를 구분한다."""
from execution_trace import traced

TOPICS={'price':'가격','orderbook':'호가','expected_price':'예상체결가','investor_flow':'투자자',
        'nav':'NAV','program_flow':'프로그램','foreign_broker_flow':'외국계 회원사',
        'member_flow':'회원사','credit_balance':'신용잔고','components':'ETF 구성종목'}


def products(api):
    tags=api.get('tags',{})
    if tags.get('product'):return tags['product']
    return ['sector' if target=='sector' else 'other' if target=='market' else 'stock'
            for target in tags.get('target',[])]


@traced('capability_catalog.py · service_index')
def service_index(onto):
    return [
        {'service':'api','connected':True,'description':'시장 데이터 조회. 업무처리는 미연결.',
         'topics':sorted({topic for api in onto.capabilities.values() for topic in api['tags'].get('provides',[])}),
         'products':sorted({product for api in onto.capabilities.values() for product in products(api)})},
        {'service':'financial','connected':False,'description':'기업 재무제표·재무비율·회계자료 조회. 다른 담당이 추후 연결.'},
        {'service':'report','connected':False,'description':'자료를 종합한 분석·전망·보고서 작성. 다른 담당이 추후 연결.'}]


@traced('capability_catalog.py · check_capability')
def check_capability(onto,product=None,topic=None,data_kind=None,series=None):
    matches=[]
    for api in onto.capabilities.values():
        tags=api['tags']
        if product and product not in products(api):continue
        if topic and topic not in tags.get('provides',[]):continue
        if data_kind and data_kind not in tags.get('data_kind',[]):continue
        if series and series not in tags.get('series',[]):continue
        matches.append(api)
    return {'status':'candidate_found' if matches else 'no_registered_candidate','owner':'api',
            'count':len(matches),'note':'후보 존재만 확인한 결과입니다. 실제 입력·출력·조회 범위는 API 담당이 검사합니다.'}


@traced('capability_catalog.py · describe_outputs')
def describe_outputs(onto,product=None,topic=None,data_kind=None,series=None):
    groups=[]
    for api in onto.capabilities.values():
        tags=api['tags']
        if product and product not in products(api):continue
        if topic and topic not in tags.get('provides',[]):continue
        if data_kind and data_kind not in tags.get('data_kind',[]):continue
        if series and series not in tags.get('series',[]):continue
        fields=api.get('columns') or api.get('outputs',{})
        groups.append({'products':products(api),'topics':tags.get('provides',[]),
                       'data_kind':tags.get('data_kind',[]),'series':tags.get('series',[]),
                       'fields':{key:{'label':spec.get('label',key),'unit':spec.get('unit')} for key,spec in fields.items()}})
    return {'groups':groups,'note':'출력 분류 참고입니다. API ID·경로·파라미터 선택은 Python이 수행합니다.'}
