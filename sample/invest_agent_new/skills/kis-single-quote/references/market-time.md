# 가격 기준시점
prepare_quote가 서울 시각과 master/calendar.csv를 사용한다.
주식 매매 가능한 영업일은 opnd_yn이다. bzdy_yn(은행업무 가능일)과 구분한다.
휴장일은 가장 가까운 과거 개장일을 찾는다. 범위 밖이면 전년도 등 추가 자료가 필요하며 추측하지 않는다.
8개 시간 구간의 안내는 knowledge/quote_policy.yaml에 정의된 사용자 업무 규칙이다.
시간표만으로 응답의 거래소·실제 체결일을 확정하지 않는다. KRX 조회를 NXT 프리/애프터 가격이라고 설명하지 않는다.
기본 venue=AUTO는 사용자 시간표의 NXT 프리/애프터 구간에서 주식 조회를 NX로, 나머지는 KRX로 준비한다.
고객이 명시한 거래소는 우선한다. ETF는 자동 전환하지 않으며 ETF 호가는 KRX만 지원한다.
reference_business_date는 캘린더상 기대 기준일이고 observed_at은 실제 확인 전 None이다.
미체결·거래정지·NXT 미대상 종목은 시간표와 실제 마지막 체결 시점이 다를 수 있다.
