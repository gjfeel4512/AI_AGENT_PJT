> 팀플 저장소 설치·실행 안내는 [상위 README](../README.md)를 먼저 읽으세요. 아래는 개발 이력이며 `outputs/`의 과거 결과는 일부 공유 예제를 제외하고 포함하지 않습니다.

# 뉴스·공시 기반 기업 분석 리포트 AI Agent — 1~3단계와 로컬 앱

**사업별 뉴스 수집(2026-10-12):** 공시 본문→사업·제품군 확인→사업별 뉴스 검색→분산 선택→분석 순서로 변경했습니다. 삼성전자 실자료에서 7개 검색·뉴스 8건을 확보했고 HBM 관련 긍정 분석이 생성됐습니다. 전체 회귀 202 통과·DB 2 건너뜀. 전체 편집 품질은 아직 미통과입니다. [검증과 한계](../docs/business_news_upgrade_20261012.md).

**작성·편집 반복 검증(2026-10-08):** 작성 → 원문 대조 검토 → 최대 한 번 재작성 → 최종 검토 흐름을 추가했습니다. 기본 Bedrock 호출 상한은 4회이며 실패 호출도 기록합니다. 전체 회귀 187 통과·전용 DB 2 건너뜀. 실제 삼성SDI 검증과 품질 판정은 [편집 Agent 개발 기록](../docs/editorial_agent_upgrade_20261008.md)을 참고하세요. 아래 기록은 각 시점의 이력입니다.

**최신 실적 표시 수정(2026-10-08):** 새 live 실행 시 자료를 새로 조회하고 삼성전자 공식 뉴스룸의 최신 실적 발표를 보완 수집합니다. 잠정실적 원문을 결과 상단에 표시하며 정기보고서 실적 비교표와 구분합니다. 저장 결과 갱신은 `새 요청으로 시작` 후 생성하세요. [수정 내용과 사용법](md/latest_earnings.md).

**예약 고도화 완료(2026-10-08 04시):** 날짜·복수 지표 과잉 제외 및 Windows 진행 기록 잠금 오류 수정. 임시 pgvector DB 통합을 포함해 **134개 모두 통과**. 저장 Bedrock 초안 무료 재검사로 2개 주장 복원, 추가 유료 호출 0회. 팀 보고를 완료하고 매시간 예약을 중지합니다. [최종 팀 보고](../docs/team_upgrade_report.md), [누적 점검 기록](../docs/hourly_upgrade_log.md). 아래 기록은 당시 상태를 보존한 이력입니다.

**21시 추가 점검(2026-10-07):** 제목만 관련 있는 자료를 분석 근거로 인정하던 오류 수정. 전체 115개 통과/DB 2개 건너뜀, 이번 예약의 실제 Bedrock 1회 성공(13,055토큰/재시도 0). 날짜·복수 지표 과잉 제외는 후속 개선 중이며 예약은 유지합니다. [팀 보고](../docs/team_upgrade_report.md), [점검 기록·Bedrock 중복 실행 방지](../docs/hourly_upgrade_log.md).

**최신 고도화 2단계 완료(2026-10-07):** 요청별 검색, 출처를 보존하는 잠정 사건 묶음, 주장별 원문 구절, 기본 1회 재검색과 자료 부족 판단 보류를 구현했습니다. 화면/JSON/Markdown에 반영. 전체 113개 통과/DB 2개 건너뜀, 신규 검색 정답 10개 통과. 실제 유료/외부 금융 자료 API 호출 0회. [코드·흐름·사용 예·평가와 한계](md/upgrade_phase2.md), [계약 예제](outputs/research_upgrade_20261007/contract/900001_2026-10-06.md), [판단 보류 예제](outputs/research_upgrade_20261007/missing-lawsuit/900001_2026-10-06.md).

**고도화 1단계 완료 기록(2026-10-07):** 수치 앞뒤 지표·부호·단위·기간 대조, 모순 요청 거부, 필터 전 초안/유지·제외 이유 기록을 보강했습니다. 당시 Python 96개 통과/DB 2개 건너뜀, 고정 정답 69개 통과(정상 수치 29개 유지/오류 24개 제외/요청 16개). 해당 작업 외부 API·유료 호출 0회. [변경 코드·흐름·평가와 한계](md/upgrade_phase1.md).

**로컬 앱 추가(2026-10-07):** 요청 입력→무료 리포트 표시→출처 확인→Markdown/JSON 다운로드 화면을 제공합니다. `powershell -ExecutionPolicy Bypass -File .\finance_agent\run_service.ps1` 후 `http://127.0.0.1:8000/` 접속. Bedrock 연결은 구현했으며 실제 유료 생성은 기본 비활성화입니다. [사용법과 검증 범위](md/local_app.md).

팀 공유 및 인수인계: [전체 결과·코드 구조·실행 흐름](md/team_handoff.md)에서 1~3단계 결과와 검증 범위를 한 번에 확인하세요.

**팀 공유 정리:** [현재 개발 결과·실행 흐름·부족한 부분·통합 준비](md/project_summary_20261007.md). 고도화 전 무료 88개 통과/DB 2개 건너뜀 당시의 경계 점검과 통합 과제 기록입니다. 해당 점검의 수치 뒤 지표/모순 요청 문제는 위 고도화 1단계에서 수정했습니다.

**앱 수정·실제 AI 검증(2026-10-07):** 재현 문제 5개 및 빈 요약 보완, 무료 88개 통과/DB 2개 건너뜀. 사용자 추가 승인으로 Bedrock 서비스 경로 1회 성공(12,126토큰/재시도 0). [수정·검증 상세](md/app_fix_and_bedrock_test.md), [삼성전자 검토 리포트](outputs/bedrock_app_test_20261007/reviewed/005930_2026-10-07.md). 원본은 별도 보존했고 앱 유료 기능은 계속 비활성화입니다.

**2단계 추가:** OpenDART·네이버 제공자, pgvector RAG, Bedrock 구조화 출력/토큰 기록을 구현했습니다. [2단계 실행·검증 문서](md/step2.md)를 읽으세요. [공식자료 3종목 결과](examples/step2_public/), [실제 Bedrock 결과](examples/step2_bedrock/), [실제 DART·네이버 3종목 결과](examples/step2_live/)가 있습니다. 공식자료·pgvector는 세 종목 성공, 실제 Bedrock은 총 3회 중 2회 성공/1회 실패입니다. DART·네이버 인증 API도 키 등록 후 세 종목 실제 조회/템플릿 리포트 저장에 성공했습니다(추가 유료 LLM 0회).

```powershell
# 루트: 키 없이 공식 과거 발표자료, 무료 템플릿/로컬 검색
powershell -ExecutionPolicy Bypass -File .\finance_agent\run_live.ps1 --mode public --company 005930 --as-of 2025-07-31
# 키/DB 설정 후 실제 DART+뉴스+pgvector+Bedrock
powershell -ExecutionPolicy Bypass -File .\finance_agent\run_live.ps1 --mode live --company 005930 --as-of 2026-10-06 --search pgvector --init-db --model bedrock
```

아래는 유지한 **1단계 mock 학습 흐름**입니다.

학생이 작은 단계로 학습할 수 있는 단일 LangGraph Agent입니다. **데모·합성 데이터**를 이용해 기업 식별부터 JSON/Markdown 저장까지 실행합니다. 주가 예측, 목표주가, 매수·매도 추천은 구현하지 않습니다.

## 바로 실행

현재 제공된 Windows 작업 환경에서는 저장소 루트에서 명령 하나로 실행합니다(이미 설치한 프로젝트 전용 `.deps` 사용).

```powershell
powershell -ExecutionPolicy Bypass -File .\finance_agent\run_mock.ps1
```

기본 기업은 `데모전자`(가상 코드 `900001`), 기준일은 재현 가능한 `2026-10-06`입니다. 빈 자료 예제는 `빈자료기업`/`900002`입니다. 실제 국내 상장기업 식별은 2단계에서 연결합니다.

```powershell
powershell -ExecutionPolicy Bypass -File .\finance_agent\run_mock.ps1 --company 900001 --as-of 2026-10-06 --news-days 7 --disclosure-days 90
```

`finance_agent/outputs/900001_2026-10-06.json`과 `.md`에 저장합니다. 같은 기업/기준일은 덮어씁니다. 보존하려면 `--output 다른폴더`를 지정하세요. [확인된 예시](examples/900001_2026-10-06.md)와 [JSON](examples/900001_2026-10-06.json)을 제공합니다.

## 다른 컴퓨터에서 독립 환경 준비

Python 3.12 이상. 패키지 최초 설치에만 네트워크가 필요하며 mock 실행에는 네트워크·API 키·AWS·DB가 필요하지 않습니다. 기존 프로젝트 환경 및 `.env`를 가져오지 않습니다.

```powershell
cd finance_agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_mock.py
.\.venv\Scripts\python.exe -m pytest tests -q
```

macOS/Linux에서는 `.venv/bin/python`을 사용하세요. `run_mock.py`가 전체 프로세스의 시간 상한을 적용합니다. 직접 `python -m steps.step1_mock`도 가능하지만 내부 시간 검사는 동기 호출 전후의 검사입니다.

## 구조와 읽는 순서

- `app/schemas.py`: Pydantic 입력·근거·리포트 계약과 source_id 확인
- `app/providers.py`: 기업 식별, 뉴스·공시·재무 조회 도구와 교체 계약
- `app/retrieval.py`: 기업·공개일 필터, URL/내용 해시/사건 중복 정리, 로컬 검색 계약
- `app/financials.py`: Python Decimal 증감률 계산
- `app/harness.py`: 비용/시간 예산, 실행 내 요청 캐시
- `app/models.py`: 결정적 가짜 모델과 후속 Bedrock 구조화 출력 팩토리
- `app/graph.py`: 상태와 조건부 분기
- `app/output.py`: JSON 및 Markdown 저장
- `steps/step1_mock.py`, `data/sample/`, `tests/`, `md/step1.md`: 실행 예제, 합성 자료, 테스트, 학습 문서

## 실행 제한

환경변수 `FINANCE_MAX_LLM_CALLS`(3), `FINANCE_MAX_TOOL_CALLS`(12), `FINANCE_MAX_DOCUMENTS`(30), `FINANCE_MAX_EVIDENCE_CHARS`(12000), `FINANCE_MAX_SECONDS`(30)를 사용합니다. 근거 길이는 모델에 전달하는 근거 JSON의 총 문자 수입니다. 너무 큰 문서는 생략하고 자료 부족을 기록합니다. 호출/자료 수 상한 초과는 오류 종료합니다. 시간 상한은 실행 진입점에서 프로세스도 종료합니다.

LLM 시도는 호출 전에 세며 재시도도 동일 예산을 사용합니다. 1단계는 자동 재시도하지 않습니다. mock 모델 1회는 실제 유료 LLM 호출 0회입니다. 실제 토큰 사용량은 제공되지 않아 `null`입니다. 캐시는 실행 내 도구명/인수 기준이며 동일 조회는 재호출하지 않습니다. 다른 실행 간 캐시는 2단계 과제입니다.

## 검증 결과와 한계

19개 테스트 통과. 기본 실행은 도구 7회(기업 식별 1, 뉴스 1, 공시 1, 재무 2, 검색 2), 가짜 모델 1회입니다. 매출 1200억원 대 1000억원으로 +20.00%, 영업이익 90억원 대 0억원으로 증감률 계산 불가를 출력합니다. 미래·기간 밖 뉴스와 중복 기사를 제외합니다. 원문 확보 여부, 발표일/사건일/수집일을 출처에 유지합니다.

**구조 검증과 출처 연결 확인은 사실성의 완전한 검증이 아닙니다.** 1단계 가짜 모델은 고정 템플릿을 사용합니다. 1단계 `run_mock.py`의 `--mode live`는 오류 종료합니다. 실제 데이터/모델 연결은 별도 `run_live.py` 및 [2단계 문서](md/step2.md)를 사용합니다. 총 41개 자동 테스트 중 기존 mock 19개를 유지했습니다.

## 후속 계획

**23시 완료:** 요청한 핵심 1~3단계 구현과 검증을 마쳤습니다. 실제 무료 서비스 실행 HTTP 201, 최종 유료 Bedrock 1회 성공(12,107토큰/재시도 0), 출처·수치·계산 검사 통과. 최종 결과는 `outputs/final_paid/`, 전체 변경 및 검증 기록은 [maintenance_log.md](md/maintenance_log.md)입니다. 매시간 예약은 삭제했고 추가 유료 테스트는 하지 않습니다. 아래 단계별 설명은 개발 이력을 보존한 것입니다.

22시 점검: 저장된 세 기업 근거의 검색 정답 9개와 오프라인 평가를 추가했습니다. 당기/전년 계정의 검색 동점을 개선해 상위 1건 정답률 3/9에서 9/9로 개선했습니다. 작은 고정 사례에 한정된 결과이며 전체 사실성 검증은 아닙니다. 현재 48개 테스트 통과/DB 통합 2개 건너뜀입니다.

2단계 통합 검증 완료: 실제 DART·뉴스 자료 → pgvector → Bedrock → JSON/Markdown을 세 종목에서 실행했습니다. 이번 배치 LLM 총 3회, 32,560토큰, 재시도 0회입니다. 결과는 `examples/step2_analysis/`, 검토 기록은 `review_notes.json`입니다. 해석 미실행/자료 부족/숫자 검사 제외를 구분합니다. 다양한 실제 검색 정답과 주장 지원 평가는 계속 보강하며 상세는 [step2.md](md/step2.md)에 기록했습니다.

3단계 진행: FastAPI `/reports`, `/health`에 mock/public/live 무료 실행, 실행 ID별 결과·로그, 안전한 실패 분류, 실패 후 마지막 호출 계수 보존 및 자식 프로세스 강제 시간 상한을 추가했습니다. 실행은 `python run_service.py`, 독립 설치는 `requirements-service.txt`를 사용합니다. [3단계 문서](md/step3.md)와 [정기 점검 기록](md/maintenance_log.md)을 확인하세요. 실제 문서 평가셋 강화와 필요한 무료 API 검증은 남아 있습니다. MCP, 메모리, 프런트엔드, Terraform은 핵심 기능 완성 후 필요할 때 추가합니다.

참고: [기존 학습 저장소](https://github.com/hosose/ai_agent/tree/step21-service-cloud-)의 README, requirements, LLM, graph/state, retrieval, harness, service, output을 읽고 단계별 한국어 문서 방식을 유지했습니다. 빈 작업 폴더에 새 프로젝트만 추가했으며 기존 저장소 전체를 복사하지 않았습니다. [LangGraph Graph API 공식 문서](https://docs.langchain.com/oss/python/langgraph/graph-api)와 [Pydantic 모델 문서](https://pydantic.dev/docs/validation/latest/concepts/models/)를 참고했습니다.

## 최근 5개년 실적 조회

live 리포트는 최근 완료된 5개 사업연도(2026년 기준 2021~2025년)의 연결 매출액·영업이익·당기순이익을 팀 DB의 agent_financial_cache에서 읽기 전용으로 조회합니다. FINANCE_TEAM_DATABASE_URL 또는 팀 루트 .env의 VECTOR_DB_* 연결 설정을 사용하며, FINANCE_DATABASE_URL(RAG DB)과 구분합니다. 누락된 연도·항목만 OpenDART 사업보고서로 보완하고, 수집값을 DB에 저장하지 않습니다. 그래프·JSON·Markdown에 값과 공시 출처를 보존하고 미확보 값을 0으로 채우지 않습니다. 기준일 이후 공시 및 연결/별도 혼합을 제외합니다. 기존 FINANCE_TEAM_AGENT_URL 경로는 리포트 생성에서 사용하지 않습니다(팀 Agent가 DB에 캐시를 쓸 수 있기 때문).
