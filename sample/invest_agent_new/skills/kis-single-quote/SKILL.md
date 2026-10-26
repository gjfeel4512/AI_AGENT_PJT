---
name: kis-single-quote
description: 현재가·호가·예상체결·회원사·ETF 요청의 의미와 출력 항목을 분류한다. API 선택과 입력 검증은 Python이 수행한다.
---
# 단일 종목 spot 의미 분석
아래 목차에서 필요한 reference만 읽고 ApiIntent 스키마로 제출한다.
- 현재가·시가·고가·저가: [현재가](references/current-price.md)
- 호가·예상체결가: [호가와 예상체결](references/orderbook-expected.md)
- 회원사·증권사 매매동향: [회원사](references/member.md)
- ETF 현재가·ETF 호가: [ETF](references/etf.md)
- 날짜와 거래시간 안내: [가격 기준시점](references/market-time.md)

종목명은 CSV 후보로 확인하고 요청한 출력만 보존한다. API ID·파라미터·고정 분류는 제출하지 않는다.
