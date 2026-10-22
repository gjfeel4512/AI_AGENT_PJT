# 투자자 매매동향
외국인·기관계·개인의 매매동향은 topic=investor_flow다. 외국계 회원사와 일반 증권사는 별개다.
개별 종목의 일별·기간 요청은 data_kind=history, series=day로 분류하고 kis-history의 기간·데이터 reference를 읽는다.
investor_types에는 foreign/institution/individual 중 요청한 대상을 보존한다. 금액과 수량을 구분한다.
시장 전체 합계는 product=other이며 entity에 등록 시장 ID(KOSPI/KOSDAQ)를 사용한다.
시장 합계 경로는 현재 준비 명세만 지원한다. 종목별 수급을 시장 전체 수치로 확대하지 않는다.
API 입력·필터·페이지 조회는 Python이 수행한다. 코드·기간 파라미터·후처리 계획을 모델이 다시 제출하지 않는다.
