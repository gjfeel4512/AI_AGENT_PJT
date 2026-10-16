# 기업 분석 리포트 AI Agent

뉴스·공시·재무 자료를 바탕으로 기업 실적, 주요 이슈, 긍정·위험 요인을 JSON/Markdown 리포트로 생성합니다. LangGraph 처리 흐름과 FastAPI 로컬 화면을 제공합니다.

## 팀플 저장소 구조

```text
agents/ai_report_agent/
├─ README.md              # 설치·실행·연동 안내
├─ 프로젝트_기획서.md
├─ docs/                  # 개발·검증 기록
└─ finance_agent/
   ├─ app/                # 분석 처리 및 API
   ├─ steps/              # CLI 및 평가
   ├─ web/                # 로컬 화면
   ├─ data/               # 합성 데이터·평가셋
   ├─ examples/           # 공유 가능한 과거 예제
   ├─ tests/              # 회귀 테스트
   ├─ .env.example        # 설정 이름 안내
   └─ requirements*.txt
```

기존 `finance_agent/`와 `docs/`의 상대 구조를 유지했습니다. 팀 공통 `agent/`, `pipeline/`, 루트 Docker Compose와는 별도로 실행하며, 팀 파이프라인과의 자동 연동은 아직 없습니다.

## 설치

Python 3.12 이상을 준비합니다. 아래 명령은 **팀플 저장소 루트**에서 시작합니다.

```powershell
cd agents/ai_report_agent/finance_agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-service.txt -r requirements-live.txt
# .env가 없는 팀원만 실행 (기존 파일은 덮어쓰지 않음)
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

macOS/Linux는 `.venv/bin/python`을 사용합니다. mock만 실행하려면 `requirements.txt` 설치로 충분합니다. 설치 패키지와 개인 캐시는 공유하지 않습니다.

## 환경 설정

개인 프로젝트의 `.env`를 `finance_agent/.env`에 복사했습니다. Git과 루트 Docker 빌드 컨텍스트에서 제외합니다. `.env.example`만 공유하며, 환경변수 값은 README나 로그에 붙여넣지 마세요. 원본 개인 프로젝트는 그대로 보존했습니다.

- mock: API 키, AWS, DB, 네트워크 없이 합성 데이터로 실행
- public: 지원 기업의 공식 발표자료 조회, 네트워크 필요
- live: `FINANCE_DART_API_KEY`, `FINANCE_NAVER_CLIENT_ID`, `FINANCE_NAVER_CLIENT_SECRET` 필요
- Bedrock: `FINANCE_AWS_REGION`, `FINANCE_BEDROCK_MODEL_ID`와 유효한 AWS 인증 필요
- pgvector: `FINANCE_DATABASE_URL`과 접속 가능한 DB 필요. 로컬 DB는 `FINANCE_POSTGRES_PASSWORD` 설정 후 이 디렉토리에서 `docker compose up -d db`로 시작 (포트 15432)

서비스와 live 실행은 **이 에이전트의 `.env`만** 읽습니다. 이미 설정된 프로세스 환경변수가 우선합니다. mock은 `.env`를 읽지 않습니다. 웹 유료 생성은 `FINANCE_ENABLE_PAID_SERVICE=1`일 때 활성화되며 Bedrock 호출 비용이 발생합니다.

## 실행

아래는 설치 때 이동한 `finance_agent/`에서 실행합니다.

```powershell
# 외부 API와 유료 모델 없이 실행
.\.venv\Scripts\python.exe run_mock.py --company 900001 --as-of 2026-10-06
# 로컬 화면/API
.\.venv\Scripts\python.exe run_service.py
# 실제 DART·뉴스 조회, 템플릿 작성 (외부 API 접근)
.\.venv\Scripts\python.exe run_live.py --mode live --company 005930 --as-of 2026-10-13
```

화면: http://127.0.0.1:8000/ · API 계약: http://127.0.0.1:8000/docs · 상태: `GET /health`.
서비스 포트는 8000입니다. 같은 포트를 쓰는 다른 프로그램이 있으면 종료하거나 아래처럼 다른 포트를 지정합니다.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.service:app --host 127.0.0.1 --port 8001
```

직접 uvicorn으로 실행하면 `.env` 자동 로딩을 거치지 않으므로 필요한 설정은 실행 환경에 지정하세요.

팀플 루트에서 실행하는 Windows 단축 명령도 지원합니다 (에이전트의 `.venv` 자동 선택).

```powershell
powershell -ExecutionPolicy Bypass -File .\agents\ai_report_agent\finance_agent\run_mock.ps1
powershell -ExecutionPolicy Bypass -File .\agents\ai_report_agent\finance_agent\run_service.ps1
```

실행 스크립트는 파일 위치를 기준으로 소스·데이터·설정을 찾습니다. CLI `--output` 상대경로는 실행 스크립트가 사용하는 `finance_agent/` 기준입니다. 외부 폴더에 저장하려면 절대경로를 지정하세요.

## 입력·출력 및 팀 연동

`POST /reports` JSON 입력 예시:

```json
{
  "company": "900001",
  "as_of": "2026-10-06",
  "mode": "mock",
  "writer": "template",
  "focus": ["financials", "issues", "positives", "risks"],
  "prompt": "실적과 주요 이슈를 정리해 주세요",
  "news_days": 7,
  "disclosure_days": 90
}
```

`company`는 기업명 또는 코드, `as_of`는 YYYY-MM-DD 기준일입니다. mock 기업은 `900001`(데모전자), `900002`(빈자료기업)입니다. `mode`는 mock/public/live, `writer`는 template/bedrock입니다. 한 번에 한 기업을 처리하며 날짜·기업·분석 범위가 모순된 입력은 거부합니다.

성공 시 HTTP 201로 `run_id`, `report`, `plan`, `reused`를 반환합니다. `report`에는 기업/기준일, 실적 비교, 요약·이슈·긍정·위험 주장, 출처, 분석 상태, 실행 정보가 포함됩니다. 정확한 필드와 제약은 `/docs`, [스키마](finance_agent/app/schemas.py), [서비스 요청](finance_agent/app/request_planner.py)을 참고하세요.

- `GET /reports/{run_id}`: 실행 상태와 저장 리포트
- `GET /reports/{run_id}/download/json`: JSON 다운로드
- `GET /reports/{run_id}/download/md`: Markdown 다운로드
- `GET /examples/final`: 공유된 과거 생성 예제 (새 API 호출 없음)

Bedrock 서비스 요청에는 `Idempotency-Key` 헤더가 필요합니다 (영문·숫자·밑줄·하이픈 8~100자). 같은 키·내용은 재사용하며 다른 내용은 409를 반환합니다. 입력 오류는 422, 유료 실행 비활성화는 403입니다.

CLI 기본 결과는 `finance_agent/outputs/{기업코드}_{기준일}.json` 및 `.md`이고, live CLI는 `outputs/step2/`를 사용합니다. 서비스 결과와 실행 기록은 `outputs/service/{run_id}/`에 저장합니다. outputs와 data/cache는 Git 제외입니다. CLI의 같은 기업·기준일 파일은 덮어쓸 수 있으므로 보존하려면 `--output`을 다르게 지정하세요.

## 검증

```powershell
# finance_agent/에서 실행: 외부 API/유료 호출 없는 기본 회귀 테스트
.\.venv\Scripts\python.exe -m pytest tests -q
```

pgvector 통합 테스트는 별도 테스트 DB 설정이 없으면 건너뜁니다. 브라우저 검증 `tests/ui_*.cjs`는 선택 사항이며 Node.js, `npm install --no-save playwright`, Microsoft Edge 및 실행 중인 로컬 서비스가 필요합니다.

개발 기록은 [기존 README](finance_agent/README.md), [팀 인수인계](finance_agent/md/team_handoff.md), [최근 검증 기록](docs/business_news_upgrade_20261012.md)을 참고하세요. 개발 기록에 연결된 과거 outputs 전체는 포함하지 않았습니다. 원문 기반 검증을 수행하지만 리포트의 모든 해석이 사실임을 보장하지 않으며, 기존 기록상 전체 편집 품질은 아직 미통과입니다.

## Docker 실행

Docker Desktop 실행 후 팀플 루트에서:

```powershell
cd agents/ai_report_agent/finance_agent
docker compose -p ai-report-agent up -d --build report-agent
docker compose -p ai-report-agent ps
docker compose -p ai-report-agent logs -f report-agent
# 중지
docker compose -p ai-report-agent stop report-agent
```

화면은 http://localhost:8000/ 입니다. `.env`는 이미지에 포함하지 않고 실행 환경으로 전달합니다. `outputs/`와 `data/cache/`는 PC 폴더에 보존합니다. 현재 Compose 설정은 유료 웹 생성을 비활성화합니다. DB는 별도로 `docker compose -p ai-report-agent up -d db`로 실행하며, 먼저 `.env`에 `FINANCE_POSTGRES_PASSWORD`를 지정해야 합니다. 컨테이너에서 DB에 접근할 때 주소는 `db:5432`입니다. 기존 PC용 DB 주소는 컨테이너에서 사용할 수 없으므로 pgvector 사용 전 별도로 설정하세요.

### 질문 원문 반영

질문 원문은 검색 계획뿐 아니라 Bedrock 초안 작성·수정과 편집 검토 입력에도 전달합니다. 작성기는 질문의 비교 관점에 답하고, 검토기는 질문 충족 여부를 유용성 평가에 반영합니다. 자료가 부족한 요청은 판단 보류와 필요한 확인 지표로 설명하며, 질문 자체를 사실 근거로 사용하지 않습니다.

### 작성 시 재무 지표 확인

실자료(live) 실행은 공시·기존 재무계정 조회 후 구조화 지표를 추가 수집합니다. 최신 3개 보고기간과 확보 가능한 최신 기간의 전년 동기를 최대 4개 기간까지 확인합니다. 최신 API 응답을 재사용하고 추가 재무 HTTP 조회는 최대 3회이며, 남은 HTTP 예산이 6회 이하면 추가 조회를 중단해 뉴스 조회 여유를 보존합니다. Bedrock 호출을 추가하지 않습니다.

`report.indicators`에는 지표명, 값, 단위, 연도·분기, 누적/기말, 연결/별도, 확보 상태, 출처 ID, 전년 비교와 한계가 저장됩니다. JSON, Markdown, 웹 화면에 동일한 표를 제공합니다. 과거 저장 리포트는 자동 갱신되지 않으며 새 요청을 생성해야 합니다.

- 매출액·영업이익·영업현금흐름·유형자산 취득 현금지출·감가상각비·이자비용·차입금 구성 계정을 정확한 ID/명칭으로 찾습니다. 복수 값 충돌, 외화, 기준일 이후 정정, 사업연도·연결/별도 불일치는 확인값으로 사용하지 않습니다.
- 영업이익률은 같은 보고서의 누적 영업이익/매출액으로 계산합니다. 차입금 합계는 단기·유동성장기·장기 3개 계정이 모두 있을 때만 합산하며 사채·리스부채를 제외합니다. 계정 누락은 0으로 처리하지 않습니다.
- 전년 동기는 같은 분기·누적기간·단위·연결/별도만 비교합니다. 영업이익률 변화는 %p로 표시합니다. 누적 금액의 전분기 성장률이나 연간 실적의 단독 4분기 실적을 계산하지 않습니다.
- 유형자산 취득 현금지출은 현금흐름표 계정으로, 전체 설비투자 계획·집행액과 동일하지 않을 수 있습니다. 감가상각·이자비용이 주석에만 있거나 계정명이 다르면 미확보입니다.
- 가동률·제품별 매출·고객 비중의 기업별 주석 표 추출은 아직 자동화하지 않았습니다. 구조화 API에서 찾지 못했다는 이유로 미공개라고 단정하지 않습니다.
- 상태: `confirmed` 확인됨, `unavailable` 미확보, `fetch_failed` 조회 실패/예산 제한, `not_comparable` 계산·출처 조건 불충족. `not_disclosed`는 향후 명시적인 미공개 근거가 확인된 경우에 사용하도록 예약했습니다.

Bedrock 작성·수정·검토 입력에 지표와 상태를 전달합니다. 기존 출처 목록에도 지표 원문/계산 근거를 연결하고, 검색 길이 제한으로 필요한 출처가 빠지면 해당 지표를 미확인으로 낮춥니다. 기존 자동 수치 검증과 편집 검토는 그대로 적용됩니다.

### 고객용 제공 기준과 화면

기본 웹 화면은 `/customer/reports` 생성·조회와 `/customer/reports/{run_id}/download/{format}`를 사용합니다. 저장된 과거 결과도 조회 시 동일 기준을 적용하며 원본 파일을 덮어쓰지 않습니다.

- `analysis`: 최종 편집 검토에서 supported로 남은 주장을 항목별로 제공합니다. 전체 리포트가 수정 대상이어도 통과한 이슈·긍정·위험 요인은 유지합니다. 각 항목의 출처·정확한 인용·수치 검사를 다시 확인하며, 문제가 있는 항목만 제외합니다.
- `financial_summary`: 제공 가능한 검토 통과 주장이 없고 확인된 실적만 있으면 Python으로 만든 공시 기반 실적 요약을 제공합니다. 미검토 초안은 재사용하지 않습니다. 실제 미확보 자료를 구체적으로 표시하고 포괄적인 사업 전망 제공 보류 문구는 사용하지 않습니다.
- `withheld`: 확인된 재무자료도 없으면 본문과 다운로드를 제공하지 않습니다.

고객용 JSON·Markdown에는 내부 점수, 편집 지시문, 실행 로그·토큰, 제외된 초안이 포함되지 않습니다. 기존 `/reports`와 원본 Markdown·감사 파일은 로컬 개발·진단용으로 유지합니다. 이 분리는 인증·권한 기능은 아니며 외부 서비스 배포 시 내부 API 접근 제어를 별도로 적용해야 합니다.

모델이 선택한 유효 인용 ID는 어휘 중복만으로 다른 구절로 바꾸지 않습니다. 인용 ID가 없는 경우 실제 인용 출처에 존재하는 인용문만 유지하고 기존 검증·편집 심사를 적용합니다.

### 간소화한 요청 화면

자료 선택 메뉴는 제거하고 웹 요청은 항상 `live`(실제 공시·뉴스)로 전송합니다. 질문·기업명은 기본값 없이 placeholder로 안내하며 기준일은 한국 시간의 오늘 날짜입니다. 미완료된 실제 자료 요청만 복원하고 완료된 과거 입력은 자동으로 채우지 않습니다. 접근성을 위한 입력 이름은 유지합니다. 데모·public 모드는 개발용 API에서 계속 지원합니다.

화면에서 Bedrock을 실행하려면 PowerShell에서 `$env:FINANCE_ENABLE_PAID_SERVICE='1'` 설정 후 `docker compose -p ai-report-agent up -d report-agent`를 실행합니다. Compose 기본값은 비활성화이며, 활성화한 실행에서는 화면의 Bedrock 선택 후 생성할 때 유료 호출이 발생합니다.
