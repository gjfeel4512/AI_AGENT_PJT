# ETF 가격과 호가
ETF 현재가는 topic=price, ETF 호가는 topic=orderbook이며 현재 상태는 data_kind=spot이다.
마스터 그룹코드 EF가 ETF, ST가 일반 주식이다. 이름만으로 상품을 확정하지 않는다.
product=auto이면 Python이 CSV로 구분한다. 명시한 상품과 CSV가 다르면 조건을 확인한다.
ETF 호가는 KRX만 지원한다. 주식 호가 API로 임의 대체하거나 NXT/통합 지원을 추측하지 않는다.
현재 마스터는 ST·EF만 수집하므로 ETN은 별도 확장 전까지 미지원이다.
NAV 추이는 data_kind=history, topic=nav로 분류하고 history reference를 읽는다. 일반 주식에 ETF NAV를 적용하지 않는다.
