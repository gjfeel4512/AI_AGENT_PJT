# history 데이터별 기준

| topic | 의미 | 주기/API 판단 |
| --- | --- | --- |
| price | 주가 | day/week/month/year는 국내주식기간별시세. minute/hour는 당일 또는 일별분봉. time은 개별 체결이며 시간봉이 아니다. |
| investor_flow | 외국인·기관계·개인 | 종목별 투자자매매동향(일별). investor_types로 열 선택. 순매수 수량은 주, 금액은 백만원. 당일 수치는 집계 지연이 있어 장중 확정치로 설명하지 않는다. |
| foreign_broker_flow | 외국계 증권사/회원사 | 외국인 투자자와 다르다. 종목별 외국계 순매수추이의 최신 체결 시계열. 날짜 입력 없음, KRX만 지원. |
| nav | ETF NAV | product=etf. day는 NAV 비교추이(일), minute/hour는 NAV 비교추이(분)의 초 단위 간격 입력. 시간별은 series=hour다. NAV 비교추이(종목)는 단일 스냅샷이므로 과거 체결 시계열 API가 아니다. |
| program_flow | 프로그램매매 | day는 프로그램 일별, time은 체결 추이. 체결 API는 날짜 입력 없이 최신 응답만 제공한다. |
| member_flow | 일반 증권사/회원사 | 현재 등록된 API는 spot 회원사다. history 명세가 없으므로 실행 불가를 안내한다. 외국계나 투자자로 바꾸지 않는다. |
| credit_balance | 신용잔고 | 신용잔고 일별추이, stlm_date 결제일로 필터한다. 대주와 융자를 구분하며 잔고 주수·비율을 전달한다. |

일반 주식 NAV 요청은 상품 불일치다. 여러 지표나 주기는 각각 requests 항목으로 나눈다.
목록의 존재와 실행 지원은 다르다. `history_apis.yaml`의 tags, inputs, columns, history.scope를 함께 참고한다.
API가 반환하지 않는 가격·필드는 계산해 꾸미지 않는다. 프로그램 거래대금 단위는 제공 명세에서 확인되지 않아 원/백만원으로 임의 표기하지 않는다.
