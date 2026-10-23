# 리포트 외 질문의 기존 기능 비교 시연

작성일: 2026-10-22 (한국 시간)

실제 수정 전 merge 코드(`1e7cc85`)와 현재 작업 코드의 Supervisor StateGraph를 동일 입력으로 실행하여 비교했다. **분류 결과·외부 조회값·최종 작성기는 가짜/고정 입력으로 대체했으며 실제 금융 API와 유료 AI는 호출하지 않았다.**

## 실행 결과

| 질문 | 증권 API 호출 | 재무 호출 | 리포트 호출 | 기존 결과·경로 비교 |
|---|---:|---:|---:|---|
| 삼성전자 현재가 알려줘 | 1 | 0 | 0 | 일치 |
| 삼성전자 부채비율 알려줘 | 0 | 1 | 0 | 일치 |
| 재작년이랑 비교하면? | 0 | 1 | 0 | 일치 |
| 삼성전자 현재가와 부채비율 알려줘 | 1 | 1 | 0 | 일치 |

**4개 시나리오 모두 통과.** 기존 호출 결과·종합 수집 결과·최종 반환 데이터 및 실행 노드 순서를 비교했다. 시각이 달라지는 조회/점검 메타데이터는 비교에서 제외했다. 후속 질문에서는 이전 대화가 재무 실행기에 그대로 전달되는 것도 확인했다.

## 실제 실행 경로

### 삼성전자 현재가 알려줘

```text
supervisor_plan -> supervisor_dispatch -> api_analyze -> candidate_search -> api_prepare -> api_execute -> record_api_result -> supervisor_dispatch -> collect_results -> finalize
```

### 삼성전자 부채비율 알려줘

```text
supervisor_plan -> supervisor_dispatch -> financial_execute -> supervisor_dispatch -> collect_results -> finalize
```

### 재작년이랑 비교하면?

```text
supervisor_plan -> supervisor_dispatch -> financial_execute -> supervisor_dispatch -> collect_results -> finalize
```

### 삼성전자 현재가와 부채비율 알려줘

```text
supervisor_plan -> supervisor_dispatch -> api_analyze -> candidate_search -> api_prepare -> api_execute -> record_api_result -> supervisor_dispatch -> financial_execute -> supervisor_dispatch -> collect_results -> finalize
```

## 검증 범위와 한계

- Supervisor가 api/financial로 분류한 요청은 기존 경로를 이용하며 report_execute로 진입하지 않는 것을 확인했다.
- 리포트 실행기를 호출하면 즉시 테스트가 실패하도록 설정했으며 네 시나리오 모두 호출하지 않았다.
- 리포트라는 단어 유무만으로 판단하는 구조는 아니다. 실제 자연어 의도 분류 결과에 따라 담당이 선택된다.
- AI 분류기를 고정했으므로 새로운 자연어 질문을 실제 모델이 언제나 정확하게 분류한다는 검증은 아니다.
- 화면의 실제 운영 시세·재무 값, AWS/KIS 연결과 자격증명은 검증하지 않았다.
- 수정본은 별도 작업 브랜치에 있으며 기존 배포 서비스를 교체하지 않았다.

## 확인 파일

- 테스트: `sample/invest_agent_new/tests/test_non_report_regression.py`
- 실행 기록: `docs/non_report_regression_evidence.jsonl`
