# 회원사 매매동향
일반 증권사·회원사·거래원의 현재 매매동향은 topic=member_flow, data_kind=spot, requested_fields=[member_flow]다.
외국인/기관/개인 투자자 수급(investor_flow)이나 외국계 회원사(foreign_broker_flow)와 구분한다.
상위 매수·매도 회원사 이름·수량을 제공하며 모든 증권사의 전체 거래량이라고 확대하지 않는다.
일반 회원사 history 실행 명세는 없다. history 요청을 spot으로 바꾸지 않는다.
시장코드는 Python이 API별 지원 범위에서 결정한다. 명시한 거래소는 venue로 보존한다.
