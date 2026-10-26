# 수급 API 선택과 후처리
- 개별 종목 일별/기간: kis.investor_by_stock_daily
- 시장 전체 장중 합계: kis.investor_time_by_market
- 시장 전체 일별 합계: kis.investor_daily_by_market
필요한 API를 read_api_spec으로 읽어 입력 출처와 출력 계약을 확인한다.
range의 from=date 입력은 Task 종료일 YYYYMMDD로 넣고 same_as는 참조 입력과 같은 값이다.
기간은 date between [시작일, 종료일], 투자자는 investor_type eq 필터로 보존한다.
후처리 순서는 filter → sort → limit → select다. 출력 계약의 표준 필드만 사용한다.
TODO 코드로 실행 계획을 제출하지 않는다. 기간 전체 수집과 필터 실행은 별도 실행기가 필요하다.
