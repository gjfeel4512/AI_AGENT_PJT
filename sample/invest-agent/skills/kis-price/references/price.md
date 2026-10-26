# 현재가 상세 절차
API 후보는 kis.inquire_price다. read_api_spec으로 실제 inputs와 출력 계약을 읽는다.
종목코드는 제공된 stocks 마스터에서 찾고 고정값은 API inputs에서 가져온다.
현재가에는 불필요한 기간·투자자 필터나 정렬을 추가하지 않는다.
prepared_only는 조회 준비 상태이며 실제 현재가 숫자를 반환한 상태가 아니다.
