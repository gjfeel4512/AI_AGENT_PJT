# 정기 점검 기록

## 2026-10-07 사용자 요청: 로컬 앱 개발

- 설계 후 사용자 개발 승인에 따라 요청 입력형 앱 구현. 예약 작업은 재생성하지 않음.
- 추가/변경: web/index.html, style.css, app.js; app/request_planner.py, service_records.py, paid_execution.py; service.py, service_execution.py, service_worker.py, models.py; run_service.py/ps1; tests/test_app.py, tests/ui_smoke.cjs 및 사용/상태 문서.
- 무료 생성→출처 확인→Markdown/JSON 다운로드, 실행 ID 결과 조회, 재열람, 과거 AI 예제. 요청 문장/선택 항목을 정규화해 작성 초점 반영. 날짜/기업 충돌과 미지원 요청은 안내.
- 디스크 요청 키 인덱스로 재전송/동시 접수/서버 재시작 후 중복 방지. Bedrock 실제 운영 기본 비활성, 모의 유료 모델로 1회 제한/실패 토큰/시간 초과 unknown 기록 검증.
- 최종 무료 테스트: 64 passed, 2 skipped(DB 미가동). 실제 Edge에서 데모 생성/다운로드/중복 재사용/재열람/저장 AI 예제/모바일 너비/JS 오류 없음 확인.
- 모바일 실적 표로 전체 화면 폭이 늘어나는 문제 수정. 외부 폰트 의존성 없음.
- 실제 유료 호출 0회, DART/네이버 외부 데이터 호출 0회. 과거 최종 유료 시도 기록과 실제 .env 유지.
- localhost 앱을 유료 비활성 상태로 실행. 실행 방법/제약/캡처는 md/local_app.md에 정리. 실제 유료 운영, 공개 배포와 종합 사실성 평가 강화는 후속 범위.

## 2026-10-06 19시 점검

- 최신 PROJECT_STATUS.md 및 step2.md 확인: 다른 작업에서 2단계 실제 자료/pgvector/Bedrock 결합 검증이 완료되어 3단계 시작 가능 상태. 과거 Bedrock 최초 3회와 후속 3회 기록은 보존한다.
- 변경: app/service.py, run_service.py, requirements-service.txt, tests/test_service.py, md/step3.md 및 README/PROJECT_STATUS에 3단계 시작 기록.
- 개선 이유: 리포트를 HTTP로 요청하고 실행별로 결과/실패/시간/토큰을 추적할 수 있게 한다. UUID 폴더로 반복 요청의 덮어쓰기를 방지한다.
- 무료 검증: 42 passed, 2 skipped. 신규 API 테스트 3개에서 실행별 저장, 입력 거부, 유료 옵션 거부, 비밀값 비노출과 실패 분류 확인. DB 미가동으로 기존 통합 2개는 건너뜀.
- 이 점검 유료 프로그램/API 호출 0회. 프로젝트 완성 후 최종 1회 테스트는 미시작.
- 남은 작업: 실제 무료 데이터 경로 API 연결, 강제 시간 상한, 실패 실행 계수, 실제 검색 평가셋. 3단계 진행 중이므로 예약 유지.

## 2026-10-06 20시 점검

- 기존 README, step2/step3 및 점검 기록과 현재 파일 확인. 3단계 진행 중이며 중복 구현 없음.
- 변경: app/service.py, app/service_execution.py, app/service_worker.py, requirements-service.txt, tests/test_service.py, md/step3.md, README/PROJECT_STATUS.
- 무료 public/live API 모드 연결. 실제 자료는 TemplateModel/로컬 검색만 사용하고 유료 모델 선택 입력은 거부한다.
- subprocess 실행 격리 및 FINANCE_MAX_SECONDS 강제 종료/회수 추가. 시간 초과는 504와 안전한 코드로 기록한다. stdout/stderr를 폐기하고 요청 임시 파일을 정리한다.
- 검증: 45 passed, 2 skipped. 실제 mock 자식 프로세스 실행, 실제 시간 초과 종료, 합성 제공자의 public/live 무료 모델 선택 테스트 통과. DB 미가동으로 통합 2개 건너뜀. 이번 점검 외부 데이터 API 호출 0회, 유료 호출 0회.
- 남은 작업: 실패 세부 실행 계수, 실제 문서 검색 평가셋 및 필요한 실제 무료 API 검증. 3단계 미완료이므로 최종 유료 테스트는 미시작, 예약 유지.

## 2026-10-06 21시 회차 점검 (20:59 수신)

- README, step2, 이전 점검 기록 및 실제 코드 확인. 3단계 실패 로그에 실행 계수가 누락되는 부분을 우선 개선.
- 변경: app/harness.py, app/graph.py, app/service_worker.py, app/service.py, tests/test_service.py 및 상태/학습 문서.
- 호출 전 계수 observer와 원자적 progress.json 저장 추가. 부모 서비스는 성공/실패/시간 초과 후 마지막 도구·모델 시도 수, 캐시/자료 수를 안전한 정수 필드로만 합친다. counts_scope로 마지막 체크포인트임을 표시한다.
- 검증: 46 passed, 2 skipped. 실제 자식 프로세스의 도구 예산을 1회로 제한해 실패 후 tool_calls=1, llm_calls=0 보존 및 민감한 입력 부재 확인. 기존 테스트 통과, DB 통합 2개는 미가동으로 건너뜀.
- 외부 데이터 API와 유료 호출 0회. 전체 프로젝트 미완료이며 최종 유료 테스트 미시작.
- 남은 핵심 작업: 실제 문서 검색 평가셋 강화, 필요한 실제 무료 API 검증. 기존 단계 범위를 유지하고 예약 계속.

## 2026-10-06 22시 점검

- 기존 단계 문서/README와 이전 기록 확인. 실제 문서 검색 평가 미완료 항목을 보강.
- 변경: data/retrieval_cases.json, steps/step3_retrieval_evaluate.py, app/retrieval.py, tests/test_retrieval_evaluation.py 및 상태 문서.
- 저장된 3종목 실제 API 근거에 당기 매출/영업이익 6개와 공시/뉴스 3개 정답을 수동 지정. 혼합 기업 후보에서 상위 1건을 평가한다. 정답 출처 누락/잘못된 기업 연결은 오류 처리한다.
- 초기 recall@1 평균 3/9. 당기와 전년 비교계정이 토큰 일치 수에서 동점이 되는 원인을 확인해 정확한 연속 구절을 우선 정렬. 개선 후 9/9. 작은 고정 사례의 결과이며 일반 검색 성능이나 사실성 보증이 아니다.
- 검증: 48 passed, 2 skipped. 기존 테스트/정답 누락 거부 검증 통과. DB 통합 2개 미가동으로 건너뜀. 평가 결과 outputs/retrieval_evaluation.json.
- 외부 API와 유료 호출 0회. 필요한 실제 무료 API 검증이 남아 3단계 최종 완료 및 유료 테스트는 아직 진행하지 않음. 예약 유지.

## 최종 유료 테스트 상태 (22시 확인)

- 23시 최종 검증 완료: outputs/final_paid_test.json 상태 completed. 유료 1회, 재시도 0회. 이후 유료 재실행 금지.
- 호출 전에 started와 시작 시각을 먼저 기록한다. started/failed/completed 또는 실행 여부가 불확실하면 재실행하지 않는다.

## 2026-10-06 23시 최종 검증 시작
- 무료 실제 서비스 검증 HTTP 201, 18건 수집, 유료 0. 핵심 3단계 구현 완료.
- 최종 유료 테스트 started. outputs/final_paid_test.json에 먼저 기록. 최대 유료 호출 1회, 재시도 금지.

## 2026-10-06 23시 완료 결과

- 실제 무료 서비스 검증: HTTP 201, 삼성전자 18건 수집/최종 출처 12건, 무료 HTTP 7회/캐시 1회, TemplateModel, 유료 0회. outputs/service_live_check/summary.json 및 실행별 결과 저장.
- 최종 Bedrock 검증: 성공, 유료 모델 1회, 12,107토큰(입력 10,700/출력 1,407), 자동 재시도 0회, 추가 HTTP 0회/캐시 8회. outputs/final_paid/에 JSON/Markdown 저장.
- 모델 초안의 근거 없는 수치 주장 1건은 기존 검사로 제외, 추가 LLM 호출 없음. 최종 7개 주장 출처 연결 100%, Python 계산 일치, 근거 없는 수치 0. 전체 사실성 보증은 아니다.
- 핵심 1~3단계 구현 및 요청 범위 검증 완료. 자동 테스트는 직전 수정 기준 48개 통과/DB 미가동으로 2개 건너뜀. pgvector는 2단계 기존 전용 DB 검증 기록을 유지하며 이번 최종 테스트는 로컬 검색 사용.
- automation 예약 삭제 성공. 더 이상의 정기 수정/유료 테스트 없음. 기존 결과와 인증정보 보존.


## 2026-10-07 앱 문제 수정 및 사용자 추가 승인 Bedrock 테스트

- 최신 지시: “일단 문제 수정하고 그 다음에 베드락 테스트도 해보자.” 기존 정기 최종 테스트와 구분되는 추가 테스트 1회 승인으로 처리. 과거 Bedrock 시도 기록과 outputs/final_paid_test.json은 그대로 보존. 예약 재생성 없음.
- 변경 파일: app/evaluation.py, request_planner.py, schemas.py, graph.py, models.py, output.py, web/app.js, web/index.html, tests/test_app_regressions.py, tests/ui_regressions.cjs, tests/test_step2.py. 관련 README/PROJECT_STATUS, md/local_app.md, team_handoff.md, app_test_review.md, app_upgrade_design.md 갱신 및 md/app_fix_and_bedrock_test.md 추가.
- 수정 이유: 응답 유실·새로고침에서 중복 요청 키 생성 방지; 값뿐 아니라 단위/부호/지표/명시 기간 검사; 제외/단독 요청 반영과 기업/상대 날짜 충돌 거부; 새 요청 실패 시 이전 결과/다운로드 숨김; 미선택 상태를 JSON/Markdown에도 보존. 저장 불가 시 실행 차단. 전년 금액을 당기 연도로 오해하는 검증 사례도 무료 회귀 검사로 보완.
- 무료 검증: 최종 코드 88 passed, DB 통합 2 skipped(전용 DB 미설정). Edge 기본 생성/다운로드/재열람/예제/모바일 및 응답 유실→새로고침/새 탭 동일 실행 ID, 422 후 결과 제거, 제외 표현, 저장 실패 시 실행 차단 성공.
- 무료 실제 데이터 사전 검사: HTTP 201, 삼성전자 기준일 2026-10-07, 18건 수집/출처 12개/비교 2개, HTTP 7회/캐시 1회, 유료 0회. outputs/bedrock_app_test_20261007/free_preflight.json.
- 실제 유료 테스트 시작: 한국시간 2026-10-07 13:59:42. outputs/bedrock_app_test_20261007/attempt.json을 배타적으로 먼저 생성. 모델 어댑터 호출 전 실행 폴더의 paid.json도 저장. SDK 최대 시도 1, 자동 재시도 없음. 기존 인증/자원 사용, 신규 구독/결제/유료 자원 없음.
- 실제 유료 테스트 완료: HTTP 201, 실행 ID 46203a4aae944850955beeee20323916. 유료 1회, 재시도 0, 22.235초, 입력 10,767/출력 1,359/합계 12,126토큰. 원본 4개 주요 주장 출처 연결 100%, Python 계산 일치, 수치/단위 검사 통과. 이번 승인 테스트 이후 추가 유료 호출 없음.
- 발견된 품질 한계: 수치 주장 4개가 검사에서 제외되어 핵심 요약이 비었고, 위험 2개는 기업 사업·재무 영향 미확인인 이슈였다. 필터 전 초안 4개는 저장하지 않아 정확한 제외 이유는 복원 불가. 무료 대체 요약(financial_summary) 코드를 추가하고 실제 모델 대신 무료 회귀 검사로 확인했으며 유료 재실행하지 않음.
- 공유용 검토본: 원본을 보존하고 검증된 계산값으로 요약 2개 보완, 영향 미확인 위험을 참고 이슈로 이동, 긍정 판단을 해석으로 표시. outputs/bedrock_app_test_20261007/reviewed/에 JSON/Markdown 저장. 6개 주요 주장 출처 연결 100%/계산 보존/수치·단위 검사 통과. 수동 의미 보완은 서비스의 자동 위험 분류 해결을 뜻하지 않는다. quality_review.json에 변경/한계 기록. 추가 유료/HTTP 호출 0.
- 단계 상태: 핵심 1~3단계 및 요청 입력형 로컬 앱 범위 유지. 평소 localhost:8000 서버의 paid_execution_enabled=false 확인. 실제 .env 유료 설정 미변경, 예약은 삭제 상태 유지.
- 남은 작업/한계: 전용 DB 통합 재실행, 넓은 자유문장 해석, 회사 위험 관련성 자동 분류, 수치 필터 전 초안 진단 기록은 후속 품질 개선 과제. 추가 유료 테스트는 실행하지 않는다. 신규 주가 예측·목표주가·매매 추천·공개 배포 기능 없음.

## 2026-10-07 현재까지 결과 정리 및 부족한 부분 점검

- 사용자 요청: 현재까지 개발한 내용과 부족한 부분 정리. 코드 통합 전 연결 규격 합의/통합 시 수정이라는 직전 대화 방향 유지.
- 작업: md/project_summary_20261007.md에 완료 기능, 코드 구조/흐름도, 검증 근거, 신규 경계 사례, 통합 과제, 팀 공유 결과/실행 안내 작성. README.md, PROJECT_STATUS.md, md/team_handoff.md에 최신 문서 연결 및 과거 테스트 수치의 시점 명확화. 서비스/분석/화면 코드 수정 없음.
- 무료 재검사: 88 passed, 전용 DB 미설정으로 pgvector 통합 2 skipped. 브라우저는 직전 성공 기록 확인이며 이번 재실행 아님.
- 신규 무료 경계 점검: outputs/current_review_probes_20261007.py 및 JSON. (1) 삼성전자 실적과 카카오 뉴스 복합 문장이 삼성전자 단일 요청으로 접수됨. (2) 실적 제외/실적만 모순 문장이 거부되지 않고 다른 항목 선택으로 바뀜. (3) 매출 1200억원을 인용한 “1200억원의 영업이익입니다.”가 수치 검사 통과. 기존 88개 테스트 밖 표현 한계로 기록하고 해결 완료로 표시하지 않음.
- 통합 관련 확인: 빈자료기업 데모는 출처 0/요약 0이어도 HTTP 201 및 succeeded. 자료 부족은 uncertainties에 있음. 전체 시스템에서 실행 완료와 분석 충분성/부분 완료를 구분해야 함. 라우터, 팀 공통 계약, 전체 요청 ID/비용 상한, 출처·자료 시각 통합과 재무 담당 중복은 코드 합칠 때 결정할 과제.
- 과거 실제 Bedrock 원본/검토본/시도 기록은 읽기만 했고 재호출 없음. 이번 외부 자료 API/유료 호출 모두 0회. 신규 예약/배포/유료 자원 생성 없음.
- 남은 품질 과제: 회사 위험 관련성, 문장형 숫자·항목 대조, 요청 모순/복합 회사 처리, 필터 전 진단 기록, 요청별 검색/평가, 전용 DB 재검증. 사용자가 요청하지 않은 통합 구현/서비스 코드 수정은 진행하지 않음.

## 2026-10-07 고도화 1단계 — 검증 기반 강화 완료

- 사용자 요청: 두 단계 고도화 중 1단계부터 개발. 수치 표현/모순 요청 수정, 제외한 주장과 이유 기록, 정상 주장 과잉 제외를 확인하는 정답 평가 확장. 검색/사건 분석 2단계는 이번에 진행하지 않음.
- 변경 코드: app/numeric_context.py 추가, app/evaluation.py·request_planner.py·graph.py 수정. 수치 앞뒤 지표/값/단위/부호/명시 기간 대조, 연결된 항목의 제외/단독 범위, 모순 문장과 체크 항목 충돌 거부. 기존 계산/리포트 계약 유지.
- 판정 기록: 실행 출력 폴더의 고유 claim_review JSON. 요청 항목 선택 후 수치 필터 전 초안, 인용 근거/계산값, 유지·제외 및 상세 이유, 필터 후 초안, 무료 요약 보완 기록. 없는 출처 실패도 기록. 동일 요청 키는 기존 실행/기록 재사용. 과거 유료 초안 미저장분 복원 없음.
- 추가 파일: data/validation_cases.json, steps/validation_evaluate.py, steps/validation_demo.py, tests/test_validation_upgrade.py, md/upgrade_phase1.md. README/PROJECT_STATUS/팀 공유/앱 문서에 최신 결과와 과거 기록 구분.
- 무료 검증: 최종 전체 96 passed, 2 skipped(전용 PostgreSQL/pgvector DB 미설정). 고정 정답 69개: 수치 53개 중 정상 29개 유지/오류 24개 제외, 요청 16개 통과. 정상 과잉 제외 0/오류 미탐지 0. 작은 고정 사례 결과이며 일반 사실성 보증 아님. 평가 결과 outputs/validation_evaluation.json.
- 실행 검증: 무료 합성 데모의 정상 매출 주장 1개 유지/지표·단위 오류 2개 제외 및 초안/이유 저장. 경로 outputs/validation_upgrade_20261007/demo/. 그래프/서비스/중복 키/없는 출처/요약 보완/판정 파일 보존 회귀 검사 통과. Edge 기본 및 응답 유실·새로고침·새 탭 재사용/실패 결과 숨김/제외 요청/저장 불가 흐름 통과.
- 이번 외부 자료 API 호출 0회, 유료 모델 호출 0회. 저장된 근거와 모의 모델 사용. 변경 후 실제 Bedrock 재검증은 수행하지 않음. 이전 final_paid_test.json 및 20261007/attempt.json 보존. 신규 예약/유료 자원 생성 없음.
- 단계 상태: 고도화 1단계 구현·무료 검증 완료. 남은 작업은 고도화 2단계 요청별 검색/사건 묶기/근거 구절/제한된 재검색, 회사 위험 관련성, 임의 복합 기업 표현, 자료 충분성/부분 완료 상태, 전용 DB 재검증 및 팀 통합 계약. 이번 변경은 자연어 전체 의미 검증을 해결한 것으로 표시하지 않음.

## 2026-10-07 고도화 2단계 — 요청별 검색과 사건 근거 연결

- 사용자 요청: “2단계 시작!” 이전에 합의한 검색/사건 분석 범위의 기본 구현과 무료 검증 진행. 별도 유료 호출 승인으로 해석하지 않음.
- 수정 이유: 고정 검색어와 서비스 작업자의 요청 문장 유실, 사건 중복 제거 시 출처 손실, 주장 출처만 있고 대응 구절이 없는 점, 요청 주제 자료 부족을 실행 성공과 구분하지 못하는 점 보강.
- 새 파일: app/research.py, data/research_cases.json, steps/research_evaluate.py, tests/test_research_upgrade.py, tests/ui_research.cjs, md/upgrade_phase2.md. 변경: graph.py, schemas.py, harness.py, retrieval.py, request_planner.py, service_worker.py, live_provider.py, news.py, models.py, output.py, web/app.js·index.html·style.css 및 상태/팀 공유/앱 문서.
- 구현: 사건 주제 6종/분석 초점으로 검색어 구성, 기업/날짜/기간/주제 필터, 재무 행 보존. LangGraph 계획→검색→점검→조건부 추가 조회. 기본 최대 2회 검색, 동일 주제 뉴스 재시도 금지, 기존 예산/시간/HTTP 상한 유지. 이미 수집한 자료가 길이 제한으로 빠진 경우 불필요한 원격 재조회 방지.
- 사건/구절: 사건 ID 또는 가까운 날짜/강한 제목 유사도로 잠정 묶음, 각 출처 보존. 주장별 원문 구절의 정확한 위치/텍스트/확보 범위/계산 참조를 저장하고 원문 일치 검증. 화면의 근거 펼치기와 Markdown/JSON에 반영. 동일 사건 확정/독립성/전체 의미 검증으로 표시하지 않음.
- 판단 보류: retrieval.status covered/partial/abstained, 미확보 주제와 자료 제외 이유 기록. 요청 분석의 근거가 없으면 모델 작성 0회, 실적 계산만 별도 참고. 미확보/제외 주제 주장은 필터 전후 초안과 topic_filter_decisions에 이유 보존. 실행 succeeded와 분석 충분성은 별도로 확인.
- 무료 검증: 최종 전체 113 passed/2 skipped(전용 PostgreSQL/pgvector DB 미설정). 신규 검색 정답 10/10, 작은 합성 정답셋 precision/recall 1.0. 기존 수치/요청 69개 및 저장 실자료 검색 정답 9개 유지. 조건부 조회 성공/실패/회차 1~3/원격 동일 요청 재시도 금지/제목뿐인 자료/길이 제한/출처·구절 변형 거부/API 작업자 전달·중복 재사용 검증.
- Edge 검증: 기존 기본 생성/다운로드/재열람/예제/모바일, 응답 유실·새로고침·새 탭 재사용/오류/저장 실패, 신규 계약 검색·출처 3개 보존·구절 펼치기·소송 판단 보류·모델 0회·모바일 모두 통과. outputs/research_upgrade_20261007/에 평가/예제/화면 저장.
- 이번 실제 외부 금융 자료 API 호출 0회, 유료 모델 호출 0회. 네이버 보완 조회와 Bedrock 검색 맥락/잠정 사건 전달은 가짜 응답으로 검사. 기존 final_paid_test.json 및 bedrock_app_test_20261007/attempt.json 보존. localhost 서버 최신 코드 반영 후 paid_execution_enabled=false 확인. 예약/신규 유료 자원/배포 없음.
- 단계 상태: 합의한 고도화 2단계 기본 구현·무료 검증 완료. 남은 한계는 제한된 주제 어휘/원문 확보 범위/잠정 사건·정정/상충 판단/의미적 위험 관련성, 전용 DB 및 실제 결합 재검증, 임의 복합 기업 요청과 팀 라우팅 계약. 일반 검색 성능/전체 사실성 완료로 표시하지 않음.
