# 리포트 생성 시간 측정 · 2026-10-23

## 조건

- 로컬 Supervisor → HTTP 리포트 Agent → 실제 공시·뉴스 수집 → Bedrock 작성·검토 → Supervisor 응답.
- 기업별 첫 측정 1회씩 순차 실행. 삼성SDI는 응답 형식 오류로 실패하여 1회 별도 재시도했다. 종목코드 요청, 기준일 2026-10-23, 전체 분석 범위로 통일.
- 모델 us.anthropic.claude-sonnet-5, 리포트 실행 상한 300초, 자동 재시도 없음.
- 기존 수집 캐시는 유지했다. 새 요청 ID이므로 저장된 완성 리포트를 재사용한 시간은 아니다.
- 전체 시간은 /ask 전송부터 응답 수신까지, 작성 시간은 리포트 서비스 execution.elapsed_seconds이다.
- 이번 로컬 환경에서는 팀 DB 조회가 실패하면 DART로 보완한다. 이 환경에서 측정한 결과이다.

## 완료된 리포트 측정값 (삼성SDI는 재시도 성공 시간)

| 기업 | 전체 응답(초) | 리포트 작성(초) | 발행 상태 | 긍정/위험 항목 |
|---|---:|---:|---|---:|
| 삼성전자 | 164.3 | 159.7 | 제한된 결과 | 0/0 |
| SK하이닉스 | 129.5 | 125.6 | 제한된 결과 | 1/1 |
| 삼성SDI | 123.3 | 120.7 | 제한된 결과 | 0/2 |
| 네이버 | 117.7 | 113.8 | 제한된 결과 | 0/1 |
| 현대차 | 127.7 | 123.5 | 제한된 결과 | 1/1 |

재시도 포함 최종 5개 기업 생성 완료(총 6회 시도). 성공 건 전체 응답 평균 **132.5초**. 리포트 작성 평균 **128.6초**.
전체 응답 중앙값 127.7초, 최단 117.7초, 최장 164.3초.

## 해석

첫 측정 5회와 삼성SDI 재시도 1회를 수행했다. 위 평균은 기업별 성공한 시도만의 표본 평균이며 장기 평균이나 보장 시간은 아니다. 자료량·캐시·모델 응답·검토 및 수정 여부에 따라 달라진다. 제한된 결과도 생성 성공 시간에 포함했으며, 실패는 평균에서 제외했다.
긍정/위험 항목이 0인 경우도 요청 범위가 빠졌다는 뜻은 아니다. 근거·편집 검증 이후 발행된 결과의 항목 수이다.

## 실행 식별자

- 삼성전자: request_id=bench-20261023-100530-005930, run_id=eb0b2d12e09a4d0ab43519b2a46b1f3a, 리포트 유료 호출=4회
- SK하이닉스: request_id=bench-20261023-100530-000660, run_id=02f40eb9c54142b78f3f4ba2148710b1, 리포트 유료 호출=4회
- 삼성SDI: request_id=bench-20261023-101506-006400, run_id=c24c0e7d115d4a479e8329a0b12f1672, 리포트 유료 호출=4회
- 네이버: request_id=bench-20261023-100530-035420, run_id=0ba79176de264d43958b24ed64e51647, 리포트 유료 호출=4회
- 현대차: request_id=bench-20261023-100530-005380, run_id=ba9fc947bd65420ab2822491a7525f8a, 리포트 유료 호출=4회

리포트 유료 호출 합계는 21회이며 Supervisor 분류·종합 호출은 별도이다. 금액은 추정하지 않았다.

원시 측정 기록·실행 기록·리포트는 로컬 .qa_non_report_screen/benchmark_20261023 폴더에 보관한다. 기존 운영 배포나 DB 데이터 변경은 하지 않았다.

첫 시도에서는 4/5건 성공했고, 그 4건의 전체 응답 평균은 134.8초였다. 삼성SDI 첫 실패는 전체16.828초·리포트11.750초였으며, Bedrock이 필수 목록 대신 parameter_name만 반환해 invalid_report로 종료됐다. 이 실패 시간은 성공 평균에서 제외했다. 실패에 든16.828초까지 5개 기업에 나누어 포함하면 평균135.9초이다.

## 생성된 리포트

- [삼성전자](<C:/Users/NT551_11TH/OneDrive/Desktop/workspace/AI_AGENT_PJT/.qa_non_report_screen/benchmark_20261023/005930-report.md>)
- [SK하이닉스](<C:/Users/NT551_11TH/OneDrive/Desktop/workspace/AI_AGENT_PJT/.qa_non_report_screen/benchmark_20261023/000660-report.md>)
- [삼성SDI](<C:/Users/NT551_11TH/OneDrive/Desktop/workspace/AI_AGENT_PJT/.qa_non_report_screen/benchmark_20261023/006400-report.md>)
- [네이버](<C:/Users/NT551_11TH/OneDrive/Desktop/workspace/AI_AGENT_PJT/.qa_non_report_screen/benchmark_20261023/035420-report.md>)
- [현대차](<C:/Users/NT551_11TH/OneDrive/Desktop/workspace/AI_AGENT_PJT/.qa_non_report_screen/benchmark_20261023/005380-report.md>)
