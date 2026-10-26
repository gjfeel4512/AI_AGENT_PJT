# 현재 시점 가격
현재가·시가·고가·저가는 topic=price, data_kind=spot이며 같은 종목이면 하나의 요청으로 묶는다.
requested_fields는 실제 요청한 price/open/high/low를 보존한다. 현재가만 요청하면 price이며 Python이 전일대비 등락폭·등락률을 함께 확보한다.
시가·고가·저가라는 단어만으로 history로 분류하지 않는다. 과거 날짜나 추이를 요청한 경우 history다.
현재가와 예상체결가를 함께 요청하면 requested_fields에 price와 expected_price를 함께 넣는다. 보완 API는 Python이 찾는다.
종목코드·API·입력값은 제출하지 않는다. 상품은 생략하면 auto, Python이 stocks.csv로 확정한다.
