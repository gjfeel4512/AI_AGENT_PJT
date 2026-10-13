"""Phase 0 파일럿 대상 기업 목록.

종목코드(stock_code)만 여기 적어두면, DAG이 corpCode.xml을 내려받아
DART 내부 고유번호(corp_code)로 자동 변환한다.

업종 4개(IT·자동차·2차전지·금융) x 10개 — 업종 내 시가총액 상위권 종목으로 채웠다.
순위는 정확한 실시간 시총 기준이 아니라 대략적인 체감 순위다(2026-10 기준, 오차 있을 수 있음).
sector_avg_pct(같은 업종 평균) 계산에 쓰이므로, 업종당 숫자가 많을수록 평균이 더 안정적이다.
자유롭게 추가/삭제/교체해서 쓰면 된다.

주의: 순수 지주회사(매출액은 작은데 자회사 지분법이익이 영업이익에 크게 잡혀서
매출 대비 영업이익률이 수백%로 왜곡되는 경우가 있음)는 sector_avg_pct를 심하게
왜곡하니 넣지 말 것. 실제로 SK스퀘어(지분법으로 SK하이닉스를 보유)가 2025년
영업이익률 623%로 나와서 IT 업종 평균이 84.75%까지 왜곡된 걸 발견하고 교체함
(2026-10-13, 실제 EKS 배포 테스트 중 발견). 금융 업종 10개는 전부 금융지주/보험/증권
지주사라 같은 효과가 있을 수 있음 - 아직 확인 안 함.
"""

PILOT_COMPANIES = [
    # --- IT (반도체/인터넷/게임) ---
    {"stock_code": "005930", "name": "삼성전자", "sector": "IT"},
    {"stock_code": "000660", "name": "SK하이닉스", "sector": "IT"},
    {"stock_code": "035420", "name": "NAVER", "sector": "IT"},
    {"stock_code": "035720", "name": "카카오", "sector": "IT"},
    {"stock_code": "009150", "name": "삼성전기", "sector": "IT"},
    {"stock_code": "066570", "name": "LG전자", "sector": "IT"},
    {"stock_code": "011070", "name": "LG이노텍", "sector": "IT"},
    {"stock_code": "259960", "name": "크래프톤", "sector": "IT"},
    {"stock_code": "036570", "name": "엔씨소프트", "sector": "IT"},
    {"stock_code": "000990", "name": "DB하이텍", "sector": "IT"},
    # --- 자동차 ---
    {"stock_code": "005380", "name": "현대차", "sector": "자동차"},
    {"stock_code": "000270", "name": "기아", "sector": "자동차"},
    {"stock_code": "012330", "name": "현대모비스", "sector": "자동차"},
    {"stock_code": "161390", "name": "한국타이어앤테크놀로지", "sector": "자동차"},
    {"stock_code": "204320", "name": "HL만도", "sector": "자동차"},
    {"stock_code": "011210", "name": "현대위아", "sector": "자동차"},
    {"stock_code": "005850", "name": "에스엘", "sector": "자동차"},
    {"stock_code": "002350", "name": "넥센타이어", "sector": "자동차"},
    {"stock_code": "086280", "name": "현대글로비스", "sector": "자동차"},
    {"stock_code": "018880", "name": "한온시스템", "sector": "자동차"},
    # --- 2차전지/화학 ---
    {"stock_code": "373220", "name": "LG에너지솔루션", "sector": "2차전지"},
    {"stock_code": "006400", "name": "삼성SDI", "sector": "2차전지"},
    {"stock_code": "096770", "name": "SK이노베이션", "sector": "2차전지"},
    {"stock_code": "051910", "name": "LG화학", "sector": "2차전지"},
    {"stock_code": "003670", "name": "포스코퓨처엠", "sector": "2차전지"},
    {"stock_code": "247540", "name": "에코프로비엠", "sector": "2차전지"},
    {"stock_code": "086520", "name": "에코프로", "sector": "2차전지"},
    {"stock_code": "066970", "name": "엘앤에프", "sector": "2차전지"},
    {"stock_code": "011790", "name": "SKC", "sector": "2차전지"},
    {"stock_code": "020150", "name": "롯데에너지머티리얼즈", "sector": "2차전지"},
    # --- 금융 ---
    {"stock_code": "105560", "name": "KB금융", "sector": "금융"},
    {"stock_code": "055550", "name": "신한지주", "sector": "금융"},
    {"stock_code": "086790", "name": "하나금융지주", "sector": "금융"},
    {"stock_code": "316140", "name": "우리금융지주", "sector": "금융"},
    {"stock_code": "032830", "name": "삼성생명", "sector": "금융"},
    {"stock_code": "000810", "name": "삼성화재", "sector": "금융"},
    {"stock_code": "138040", "name": "메리츠금융지주", "sector": "금융"},
    {"stock_code": "071050", "name": "한국금융지주", "sector": "금융"},
    {"stock_code": "005940", "name": "NH투자증권", "sector": "금융"},
    {"stock_code": "006800", "name": "미래에셋증권", "sector": "금융"},
]
