# Supervisor → 리포트 Agent 호출 연결 (2단계)

후속 3단계가 구현되어 현재 upstream 입력을 수용합니다. 아래의 2단계 당시 제한은 이력이며 최신 동작은 [3단계 문서](report_supervisor_upstream_v3.md)를 참고하세요.

## 구현 범위

`codex/report-supervisor-input`에서 1단계 입력 계약 위에 연결한다. 실제 배포와 유료 모델 호출 없이 검증한다.

- `workflow.py`: report 작업을 report_execute로 라우팅하고 실행 후 dispatch로 복귀한다. 다른 Agent 경로는 유지한다.
- `report_client.py`: 기업코드를 명시 값 또는 종목 마스터의 기업명으로 확정하고 기준일을 전달한다. 모호한 기업·상대 날짜는 needs_input으로 처리한다. 기본 기준일은 API에서 전달하는 한국 날짜다.
- `api.py`: REPORT_AGENT_URL 설정에 따라 실행기를 주입한다. /ask 입력은 선택적으로 request_id, report_context를 받는다. reports 응답에 리포트 JSON·출처·그래프용 데이터·실행 상태를 보존한다. 기존 answer/messages 필드는 유지한다.
- 리포트 서비스: POST /integration/reports가 1단계 계약을 검증한 뒤 기존 고객 리포트 생성 경로를 사용한다. DB 저장 경로를 추가하지 않는다.

## 설정과 요청

Supervisor 서버 환경에 REPORT_AGENT_URL을 실제 리포트 서비스의 내부 주소로 설정한다. 예: http://report-agent:8000. 로컬 프로세스라면 http://127.0.0.1:8000. Kubernetes 내부에서는 별도 report-agent Service 및 Deployment가 필요하며 이번 변경은 이를 배포하지 않는다.

REPORT_AGENT_WRITER 기본값은 template이다. 실제 Bedrock 작성은 이 값을 bedrock으로 지정하고 리포트 서비스의 FINANCE_ENABLE_PAID_SERVICE=1 및 AWS 설정이 모두 준비됐을 때만 사용할 수 있다. 브라우저가 writer를 지정하지 않으며 자연어 요청으로 유료 기능을 활성화하지 않는다.

```json
{
  "question": "삼성전자 리포트 생성",
  "request_id": "report-request-0001",
  "report_context": {
    "company": "005930",
    "as_of": "2026-10-22"
  }
}
```

기업명이 종목 마스터에서 단일 기업으로 식별되면 report_context 없이도 단독 요청이 가능하다. Bedrock 리포트에는 request_id를 반드시 명시한다. 다음 단계에서 화면도 이 값을 생성·보존하도록 연결한다. request_id는 동일한 요청의 재확인에는 유지하고 사용자가 새 실행을 선택하면 새로 생성한다.

## 중복·실패 처리

- 리포트 호출은 HTTP 1회이며 자동 재시도 및 리다이렉트 추종을 하지 않는다.
- 서비스 연결 5초, 응답 대기 330초로 제한한다. 시간 초과는 unknown이며 완료/실패로 단정하지 않는다.
- 동일 request_id는 최대 하나의 리포트 생성에 사용한다. Supervisor 재계획으로 task_id가 바뀌어도 중복 생성하지 않는다. 같은 ID로 내용이 달라지면 409로 거부한다. 한 요청에서 여러 기업의 리포트를 별도로 생성하는 것은 아직 지원 범위가 아니다.
- 202 응답은 running으로 전달한다. 연결 실패와 비정상 응답은 외부 주소·자격증명 원문을 노출하지 않는 메시지로 전달한다.
- 단독 리포트 답변은 최종 LLM으로 다시 작성하지 않는다. 리포트 본문은 reports[n].report에 원본 구조로 전달한다. 그래프·다운로드 화면은 4단계에서 연결한다.

## 선행 자료: 다음 단계의 경계

3단계에서 전달받은 재무·증권 자료를 실제 작성에 사용하도록 수정해야 한다. 아직 선행 자료를 받아서 다시 조회하거나 버리는 실행은 하지 않는다. `/integration/reports`는 upstream이 있으면 upstream_not_supported(409)로 거부한다.

현재 재무 Agent의 /ask 결과는 answer 문자열이므로 report_input 구조가 없으면 Supervisor에서 needs_input으로 멈춘다. 이를 성공한 재무 숫자로 추정하지 않는다. 단독 리포트 경로는 기존 리포트 수집기를 사용한다.

## 검증

- 리포트 서비스: 입력 계약·검증 API·단독 리포트 생성·요청 재사용·task ID 변경 후 재확인·선행 입력 거부·기존 결과 API 검증.
- Supervisor: 실제 StateGraph의 report_execute 분기, /ask reports 응답, HTTP 오류·시간 초과·설정 누락·기업 미확정·유료 요청 ID 누락 검증.
- 전부 오프라인 가짜 전송과 무료 템플릿을 사용한다. 테스트는 DB·실제 외부 API·유료 모델을 호출하지 않는다.

검증 결과: 리포트 경계·계약·회귀 42개, Supervisor 분기·API·호출 16개, 합계 58개 통과. Supervisor → 리포트 HTTP 경계 → 원본 결과·출처 반환 및 동일 요청 재사용을 실제 두 코드 사이의 로컬 테스트 전송으로 확인했다.
