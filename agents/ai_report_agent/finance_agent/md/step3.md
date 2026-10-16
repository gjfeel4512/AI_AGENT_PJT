# 3단계 — 로컬 API와 실행별 기록

## 첫 구현: 무료 mock 서비스

2단계 통합 검증은 PROJECT_STATUS.md에 기록된 상태로 완료되어 3단계를 시작했다.
기존 CLI는 유지하고 `app/service.py`에 FastAPI 앱을 추가했다.
API는 `mode=mock`(기본), `public`(고정 공식 보도자료), `live`(DART/네이버)를 지원한다.
public/live는 무료 TemplateModel과 로컬 검색만 사용하며 Bedrock/model 선택 인수는 받지 않는다.
live는 프로젝트 `.env`의 기존 DART/네이버 인증정보가 필요하다.

독립 가상환경에서 `pip install -r requirements-service.txt` 후
`python run_service.py`를 실행한다. 현재 작업 환경의 Python 3.12에서는 프로젝트 `.deps`를 사용한다.
서비스는 `127.0.0.1:8000`에서 실행되며 `/docs`에서 입력을 확인할 수 있다.

- `GET /health`: 프로세스 생존, 지원 모드, 유료 실행 비활성 확인. DB와 외부 API 연결을 검사하지 않는다.
- `POST /reports`: `{"company":"데모전자","as_of":"2026-10-06"}` 입력. 성공은 HTTP 201과 `run_id`, `report` 반환.
- 각 실행은 `outputs/service/<run_id>/`에 JSON/Markdown과 `execution.json`을 저장한다. 동일 기업/기준일 요청도 덮어쓰지 않는다.
- 로그에는 시작 UTC 시각, 상태, 소요 시간, 토큰(null이면 미제공), 유료 호출 수 및 안전한 실패 코드를 기록한다. 예외 본문과 인증정보는 기록하지 않는다.
- 입력 오류는 422, 실행 예산 초과는 429, 실행 오류는 500, 기록 저장 불가는 503, 강제 시간 초과는 504이다.
- 실행은 별도 자식 프로세스에서 진행하며 `FINANCE_MAX_SECONDS`(기본 30초)를 넘으면 종료 후 회수한다. 출력/오류 원문은 폐기한다. 요청 임시 파일은 실행 종료 후 삭제한다.

공식 자료 모드 예: `{"company":"005930","as_of":"2025-07-31","mode":"public","news_days":8}`.
실제 인증 API 예: `{"company":"005930","as_of":"2026-10-06","mode":"live"}`.
public은 2025 Q2 고정 3종목 발표자료만 지원하며 범용 뉴스 조회가 아니다.

검증: 검색 평가 테스트 2개와 API/worker 테스트 7개 포함 **48개 통과, DB 통합 테스트 2개 건너뜀**.
mock는 실제 자식 프로세스로 실행하고 시간 초과 종료도 확인했다.
public/live의 제공자 선택 및 무료 템플릿은 합성 응답으로 검증했으며 이번 점검에서 외부 API를 호출하지 않았다.
[FastAPI 공식 테스트 문서](https://fastapi.tiangolo.com/tutorial/testing/)의 TestClient를 사용한다.

## 남은 작업

실행별 `progress.json`에 도구·모델 호출 시도 수, 캐시 사용 수, 수집 자료 수를 호출 전에 기록한다.
worker 실패나 강제 종료 후에도 부모 서비스가 마지막 기록을 `execution.json`에 합친다.
`counts_scope=last_checkpoint`는 마지막으로 저장된 계수라는 뜻이며 호출 성공 수가 아니다.
worker 초기화 전에 종료되면 계수는 없고, 실패 토큰은 미확인(null)이다. 입력/인증값은 progress에 기록하지 않는다.

## 저장된 실제 근거 검색 평가

`data/retrieval_cases.json`은 삼성전자/SK하이닉스/현대차 저장 근거에서 수동 지정한 9개 정답이다.
당기 연결 매출/영업이익 6개와 뉴스/공시 3개를 포함한다. 세 기업 근거를 섞어 기업 필터도 적용한다.
`python -m steps.step3_retrieval_evaluate`로 무료 오프라인 실행하며 `outputs/retrieval_evaluation.json`에 저장한다.
현재 LocalSearch의 상위 1건 평균 recall은 1.0(9/9)이다. 최초 평가 3/9에서 정확한 연속 구절 우선으로 개선했다.
토큰 일치만으로 동점인 전년 비교계정이 먼저 나오는 문제를 줄인다. 단어별 일치와 source_id 순서를 후속 기준으로 유지한다.
평가 후보는 이미 저장한 발췌이며 전체 수집 원문이 아니다. 이 작은 고정 정답셋은 일반 의미 검색,
pgvector 품질, 주장 지원이나 사실성 검증을 대체하지 않는다.

23시 실제 무료 서비스 검증 완료: 삼성전자 live 요청 HTTP 201, 18건 수집, 최종 출처 12건,
유료 호출 0회. 기존 인증을 사용해 무료 HTTP 7회와 캐시 1회를 확인했다.
핵심 3단계 및 요청 범위 검증을 완료했다. 최종 유료 Bedrock 테스트는 1회 성공/12,107토큰,
재시도 없이 종료했다. 결과는 `outputs/final_paid/`, 시도 기록은 `outputs/final_paid_test.json`이다.
정기 예약은 삭제했다. 추가 유료 테스트를 실행하지 않는다.
실패 시 HTTP/임베딩의 세부 계수까지는 아직 확보하지 않는다.
외부 공개 서비스 운영을 위한 인증/배포는 현재 범위에 포함하지 않는다.
유료 테스트는 전체 핵심 구현 완성 후에만 단 1회, 자동 재시도 없이 수행한다.
