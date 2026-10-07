"""Phase 0 파일럿 대상 기업 목록.

종목코드(stock_code)만 여기 적어두면, DAG이 corpCode.xml을 내려받아
DART 내부 고유번호(corp_code)로 자동 변환한다. 아직 업종/기업을 확정하지
않으셨다면 아래는 IT·제조·금융 세 업종에서 4/3/3개씩 뽑은 기본값이다.
자유롭게 추가/삭제/교체해서 쓰면 된다.
"""

PILOT_COMPANIES = [
    {"stock_code": "005930", "name": "삼성전자", "sector": "IT"},
    {"stock_code": "000660", "name": "SK하이닉스", "sector": "IT"},
    {"stock_code": "035420", "name": "NAVER", "sector": "IT"},
    {"stock_code": "035720", "name": "카카오", "sector": "IT"},
    {"stock_code": "373220", "name": "LG에너지솔루션", "sector": "제조"},
    {"stock_code": "005380", "name": "현대차", "sector": "제조"},
    {"stock_code": "000270", "name": "기아", "sector": "제조"},
    {"stock_code": "105560", "name": "KB금융", "sector": "금융"},
    {"stock_code": "055550", "name": "신한지주", "sector": "금융"},
    {"stock_code": "032830", "name": "삼성생명", "sector": "금융"},
]
