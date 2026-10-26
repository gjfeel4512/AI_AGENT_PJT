# Supervisor → 리포트 Agent 입력 계약 v1

기준: `origin/merge/all-branches` 1e7cc85 (2026-10-22).

## 이번 단계와 다음 단계

이번 변경은 입력 계약, Supervisor의 요청 조립 함수, 수신 측 입력 검증 API만 추가한다. 기존 `/ask`, 서비스 라우팅, 리포트 생성 API의 동작은 바꾸지 않는다. 배포하지 않았으며 유료 AI와 DB를 호출하지 않는다.

다음 단계에서 `report_execute` 및 HTTP 호출을 연결하고, 전달받은 재무·시장 자료를 실제 리포트 작성에 사용하도록 수집 흐름을 수정한다. 검증 API에 전달했다고 리포트가 생성되거나 자료가 사용되는 것은 아니다.

## 계약 파일

- `contracts/report-input-v1.schema.json`: 팀 공통 HTTP 입력 JSON Schema.
- `contracts/report-input-v1.example.json`: 단독 리포트 요청 예제.
- `agents/ai_report_agent/finance_agent/app/supervisor_input.py`: 수신 측 Pydantic 모델.
- `sample/invest_agent_new/report_input.py`: Supervisor 측 순수 요청 조립 함수.

## 필드

| 필드 | 규칙 |
|---|---|
| schema_version | `1.0` |
| request_id | Supervisor가 생성·보존하는 요청 키. 8~100자의 영문·숫자·하이픈·밑줄. 네트워크 재시도에는 동일 키, 사용자가 새 실행을 요청하면 새 키. 실제 중복 실행 방지 연결은 다음 단계. |
| task_id | Supervisor RoutePlan의 report 작업 ID |
| company | Supervisor에서 확정한 6자리 종목코드. 기업명이 미확정이거나 여러 기업이면 확인 질문으로 되돌리고, 임의로 선택하지 않음. |
| as_of | YYYY-MM-DD. 후속 질문에서 해석한 날짜도 이 값으로 확정해서 모든 Agent에 동일하게 전달. |
| prompt | report 작업에 해당하는 요청 문장, 공백 제외 내용 필수, 최대 1,000자. Supervisor 전체 입력 상한 2,000자와 다르므로 초과 시 조용히 잘라내지 않음. |
| focus | financials / issues / positives / risks. 빈 배열이면 기존 리포트 기본 범위. |
| news_days / disclosure_days | 기본 7 / 90일. 각각 1~365 / 1~730. 5개년 실적 범위와 별개. |
| mode | live 고정 |
| writer | template 기본. bedrock은 서버에서 승인된 설정에 따라 명시적으로 지정. 자연어만으로 유료 실행을 허용하지 않음. |
| persist_financials | false만 허용. 리포트에서 보완한 실적의 DB 저장 금지. |
| upstream | report 작업의 depends_on에 해당하는 재무·증권 결과만 전달. 최대 20개. |

## 선행 결과

각 항목은 `task_id`, `service`(financial/api), `status`, `financials`, `market_values`, `note`를 가진다.

- `ok` / `partial`에만 검증할 숫자를 포함할 수 있다.
- `failed` / `not_connected` / `needs_input`은 숫자 목록을 비우고 상태와 설명을 전달한다. 실패를 0원으로 바꾸지 않는다.
- 재무 숫자: 기업코드, metric/value/unit/basis/year/quarter/period, 출처.
- 시장 숫자: 기업코드, metric/value/unit/observed_at, 출처.
- 출처: source_id, 원문 URL, provider, 공개 시각(published_at, 시간대 필수).
- 금액은 문자열 소수로 전달하면 부동소수점 손실을 피할 수 있다. 0과 적자는 유효하며 NaN/Infinity는 허용하지 않는다.
- 출처·관측 시각을 기준일과 대조하며 연결/별도·기간·단위를 보존한다. 중복 항목은 상위 담당에서 조정한 뒤 전달한다.
- note는 상태 설명이며 숫자 근거로 사용하지 않는다.

현재 재무 `/ask` 어댑터는 answer 텍스트만 반환한다. 이 문자열에서 금액을 추정해서 `financials`를 만들지 않는다. 다음 단계에서 출처를 포함한 구조화 응답 경로를 연결해야 한다. 그전에는 명시적으로 `not_connected` + 빈 숫자 목록을 전달할 수 있다.

## Supervisor에서 조립

```python
from datetime import date
from report_input import build_report_input

# task는 service='report'인 기존 ServiceTask.
body = build_report_input(
    task,
    request_id='supervisor-request-0001',
    company_code='005930',
    as_of=date(2026, 10, 22),
    dependency_results=results,
)
```

`results[선행작업ID]['report_input']`에 위 선행 결과 블록을 넣는다. 함수는 depends_on에 포함된 결과만 복사하고 입력을 변경하지 않는다. 선행 결과 자체가 없거나 report_input 블록이 없으면 명시적으로 실패한다. 의존성 없는 리포트 요청은 upstream=[]로 조립된다. 이후 수신 측 모델로 전체 입력을 검증한다.

## 입력만 검증하기

리포트 서비스의 `POST /integration/report-input/validate`에 계약 예제를 보낸다. 정상 입력은 정규화한 입력을 HTTP 200으로 반환하고, 계약 위반은 HTTP 422로 반환한다. 이 경로는 DB·자료 조회·LLM·리포트 저장을 실행하지 않는다. 기존 생성 경로 `/reports` 또는 `/customer/reports`에는 이 봉투 형식을 그대로 보내지 않는다.

## 검증

입력 계약·부작용 없는 검증 API·기존 리포트 한도 처리 및 고객 결과 회귀 테스트 39개 통과. 별도 worktree의 긴 Windows 경로 때문에 처음 실행한 기존 테스트 1개가 파일 저장에 실패했으며, 짧은 임시 경로로 실행해 39개 전체 통과를 확인했다. 실제 DB·외부 자료·유료 모델 호출 및 배포는 하지 않았다.
