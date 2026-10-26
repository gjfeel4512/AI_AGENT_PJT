---
name: kis-history
description: 종목별 주가·투자자·프로그램·외국계·ETF NAV·신용잔고 시계열 요청을 분류하고 기간 기본값과 실제 API 조회 범위를 구분한다.
---

# KIS history

LLM은 종목·상품·데이터 종류·주기·기간·출력 열을 `ApiIntent(data_kind=history)`로 연결한다.
API 선택·필수 파라미터·CSV 코드·페이지 조회·응답 필터는 Python이 수행한다. API를 다시 제출하는 LLM 도구는 없다.

- 기간이 명시되거나 빠진 경우: [기간 규칙](references/range-rules.md)
- 주가·NAV·투자자·프로그램·외국계·회원사·신용 구분: [데이터별 기준](references/data-types.md)

`knowledge/history_apis.yaml`이 실행 가능한 API·파라미터·응답 열의 원본이다.
`history_policy.yaml`은 기본값·지원 한계다. 누락을 0으로 채우거나 최신 응답을 과거 응답으로 바꾸지 않는다.
