# 호가와 예상체결
매도·매수 가격과 잔량은 topic=orderbook, requested_fields=[orderbook]이다.
예상체결가는 topic=expected_price, requested_fields=[expected_price]다. 둘 다 현재 상태 요청이면 data_kind=spot이다.
예상체결가는 주문 집계에 따른 예상값이며 실제 체결가격이나 확정 종가가 아니다.
호가는 10단계 표로 처리한다. 응답 그룹과 API 입력·시간대 판정은 Python이 담당한다.
호가·예상체결을 price_kind나 trade_session 키로 제출하지 않는다. 제출 항목은 ApiIntent 스키마를 따른다.
