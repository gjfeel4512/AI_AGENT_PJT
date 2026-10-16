# 2단계: 실제 자료 제공자와 pgvector RAG

## 목표와 구조

1단계 단일 Agent 그래프를 유지하고 데이터/검색/작성 제공자를 교체했다. 기업 식별 → 뉴스·공시·재무 수집 → 검색·점검 → 필요한 전년 재무만 추가 조회 → 구조화 작성 → 검증 → 저장 순서다. 금액 계산은 Python으로 수행한다.

- `app/dart.py`: 기업코드 ZIP, 공시 목록·원문, 최신 정기보고서와 재무계정
- `app/news.py`: 네이버 제목·검색 요약 뉴스. 기사 본문을 읽었다고 표현하지 않는다.
- `app/http_client.py`: HTTP 요청/응답 크기 상한, 실행 간 디스크 캐시, 비밀이 없는 오류
- `app/vector_search.py`, `sql/001_vector.sql`: 청크/출처 JSON 저장, 기업·공개일·현재 버전 필터, pgvector 검색
- `app/models.py`: 무과금 TemplateModel 및 Bedrock 구조화 출력/토큰 기록
- `app/evaluation.py`: 검색 precision/recall과 보고서 연결/숫자 검사를 분리
- `app/public_provider.py`: 키 없이 3종목의 고정 공식 2025 Q2 발표자료를 실제 조회하는 제한된 테스트 제공자

## 환경과 실행

Python 3.12 이상. 현재 환경에는 프로젝트 `.deps`가 설치되어 있다. 새 컴퓨터는 `finance_agent`에서:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-live.txt
```

`.env.example`을 참고해 본인이 프로젝트 `.env`에 설정한다. 기존 저장소 `.env`는 읽지 않는다. 실키를 코드/문서/채팅에 입력하지 않는다.

- `FINANCE_DART_API_KEY`: OpenDART 인증키
- `FINANCE_NAVER_CLIENT_ID`, `FINANCE_NAVER_CLIENT_SECRET`: 네이버 뉴스 API
- `FINANCE_BEDROCK_MODEL_ID`, `FINANCE_AWS_REGION`, `AWS_BEARER_TOKEN_BEDROCK`: Bedrock(기본 AWS 자격증명 체인도 가능)
- `FINANCE_DATABASE_URL`: pgvector 설치 PostgreSQL DSN
- `FINANCE_POSTGRES_PASSWORD`: 별도 compose DB 비밀번호

프로젝트 `.env` 안의 기존 이름 `AWS_REGION`, `BEDROCK_CHAT_MODEL`, `DATABASE_URL`, `DART_API_KEY`도 별칭으로 지원하며 프로젝트 접두사 변수가 우선한다. LangSmith 추적은 이번 실행에서 비활성화한다.

저장소 루트에서 기본 무과금 템플릿/로컬 검색으로 실제 API를 연결한다:

```powershell
powershell -ExecutionPolicy Bypass -File .\finance_agent\run_live.ps1 --mode live --company 005930 --as-of 2026-10-06
```

DART 키가 없으면 오류 종료한다. 네이버 설정만 없으면 뉴스 자료 부족을 기록하고 DART 분석은 계속한다. 실패 기록에는 오류 종류와 모델 시도 수만 저장하며 키/전체 URL/SDK 원본 오류는 출력하지 않는다.

## PostgreSQL·pgvector

기존 pgvector DB를 써도 된다. 별도 로컬 DB가 필요하면 `.env`에 비밀번호를 직접 넣고:

```powershell
docker compose --env-file .\finance_agent\.env -f .\finance_agent\compose.yaml up -d
```

DSN: `postgresql://finance_agent:<본인 비밀번호>@127.0.0.1:15432/finance_agent`. 비밀번호 URL 특수문자는 인코딩한다. 실행:

```powershell
powershell -ExecutionPolicy Bypass -File .\finance_agent\run_live.ps1 --company 005930 --as-of 2026-10-06 --search pgvector --init-db
```

`--init-db`는 `vector` 확장과 전용 `finance_agent.chunks` 테이블/인덱스를 만든다. 기존 학습 테이블은 변경하지 않는다. 처음 확장 설치 권한이 필요하다. 같은 본문은 다시 임베딩하지 않고 메타데이터를 보존한다. 기업·공개일·뉴스/공시 기간·현재 source_id와 내용 해시·임베딩 모델을 SQL에서 필터링하므로 오래된 버전 청크를 섞지 않는다. 계산에 필요한 재무계정을 우선 보존한다. 작은 데이터는 정확 검색이며 ANN은 회수율 평가 후 추가한다.

기본 무료 384차원 해시 임베딩은 단어/한글 2글자 조각의 어휘 유사도다. **의미 임베딩이 아니며 유료 임베딩 API를 호출하지 않는다.** 제공된 Titan 설정도 이번에는 사용하지 않았다.

## 실제 Bedrock 작성

```powershell
powershell -ExecutionPolicy Bypass -File .\finance_agent\run_live.ps1 --company 005930 --as-of 2026-10-06 --search pgvector --model bedrock
```

모델 ID는 환경변수로 받고 토큰 없는 모델/추론 프로필 조회로 확인한다. 이 조회는 실제 추론 권한/성공을 보증하지 않는다. `with_structured_output(Draft, include_raw=True)`로 초안을 바로 얻는다. SDK 추가 재시도 0, 작성 호출 1회, JSON 변환용 추가 호출 0이다. 모델이 근거/Python 계산에 없는 숫자를 추가하면 주장을 제외하고 불확실성에 기록한다. 존재하지 않는 source_id는 오류로 거절한다.

## 3종목 실제 테스트 결과

키가 없는 DART·네이버 경로와 별개로 공식 2025년 2분기 보도자료를 네트워크로 조회했다. 이 `public` 제공자는 고정 URL에 한정되며 최신 범용 뉴스/DART 검증의 대체가 아니다. 기준일은 재현 가능한 2025-07-31이며 7월 24일 발표 포함을 위해 뉴스 기간 8일을 지정한다.

```powershell
powershell -ExecutionPolicy Bypass -File .\finance_agent\run_live.ps1 --mode public --company 005930 --as-of 2025-07-31 --news-days 8 --search pgvector --init-db
powershell -ExecutionPolicy Bypass -File .\finance_agent\run_live.ps1 --mode public --company 000660 --as-of 2025-07-31 --news-days 8 --search pgvector
powershell -ExecutionPolicy Bypass -File .\finance_agent\run_live.ps1 --mode public --company 005380 --as-of 2025-07-31 --news-days 8 --search pgvector
```

| 종목 | 공식자료+pgvector+템플릿 | 실제 Bedrock 작성 | 확인 결과 |
|---|---|---|---|
| 삼성전자 005930 | 성공 | 1회 성공, 3,885 토큰 | 매출 746,000억원/영업이익 47,000억원. 반올림된 조원 값 환산. 전년 숫자 미확보로 YoY 생략 |
| SK하이닉스 000660 | 성공 | 1회 성공, 5,139 토큰 | 매출 YoY +35.37%, 영업이익 +68.47%. Python 계산 |
| 현대차 005380 | 성공 | 1회 시도 후 호출 오류 | 매출 YoY +7.25%, 영업이익 -15.82%. Python 계산. 유료 재시도 없음 |

실제 Bedrock 시도 총 3회, 성공 2회, 실패 1회. 성공 응답 확인 토큰 합계 9,024; 실패 호출 토큰/과금은 미상이다. 현대차 오류 원본을 노출하지 않아 상세 원인은 미확인이다. 삼성전자 초안의 모델 계산 영업이익률 6.3% 주장 1개를 추가 호출 없이 제외했고 파이프라인에 같은 숫자 검사를 추가했다. 수치 목록/연결 검사는 문맥·인과관계·사실성 전체를 보증하지 않는다.

결과: `examples/step2_public/`의 3종목 JSON/Markdown; `examples/step2_bedrock/`의 2개 성공 리포트, 현대차 실패 기록, 기계적 검사 결과. 임시 localhost:15432 PostgreSQL/pgvector로 검증했고 그 컨테이너는 완료 후 종료한다. 기존 localhost:5432 DB는 검증하지 않았다.

## 테스트와 평가

독립 venv, `finance_agent` 폴더:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
$env:FINANCE_TEST_DATABASE_URL = '<전용 테스트 DB DSN>'
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe -m steps.step2_evaluate examples/step2_bedrock --output outputs/evaluation.json
```

**41개 통과**: 기존 19개 + 2단계 22개, 실제 pgvector DB 테스트 2개 포함. DB 미설정이면 39개 통과/2개 건너뜀을 예상한다. 자동 테스트의 DART/네이버 응답은 합성이다. 이후 키 등록 후 별도로 두 인증 API의 실제 요청도 아래 세 종목에서 검증했다.

### DART·네이버 실키 재검증 — 2026-10-06

기준일 2026-10-06, 뉴스 7일, 공시 90일, 로컬 검색 및 무과금 템플릿으로 실행했다. 실제 인증을 사용하되 키를 출력/복사하지 않았고 추가 유료 LLM은 호출하지 않았다.

| 종목 | 실제 수집 | 최종 뉴스/공시/재무 근거 | 공시 원문 발췌 | 결과 |
|---|---:|---|---:|---|
| 삼성전자 005930 | 18건 | 3/5/4건 | 2건 | 저장 성공 |
| SK하이닉스 000660 | 18건 | 3/6/4건 | 2건 | 저장 성공 |
| 현대자동차 005380 | 18건 | 8/4/4건 | 1건 | 저장 성공 |

세 종목 모두 최신 공개 2026년 Q2 연결 분기 매출액/영업이익과 전년 동기 값을 확보해 Python으로 비교했다. 미래 공개 자료 제외, 뉴스 기간, 뉴스 요약 범위, 출처 연결, 계산 결과 보존 검사를 통과했다. 삼성전자와 SK하이닉스는 근거 길이 상한으로 일부 자료를 제외했으며 이를 불확실성에 기록했다. 제목/내용/사건 중복 정리도 있어 최종 근거 수는 수집 수와 다르다.

결과는 `examples/step2_live/`의 JSON/Markdown과 `validation_summary.json`이다. 이번 실행은 실제 데이터 연결/저장 검증이며 LLM 분석 품질 검증은 아니다. 후속 통합 검증은 아래와 같이 완료했다.

검색은 관련 근거 precision/recall, 보고서는 출처 연결/숫자 근거/계산 보존을 별도로 평가한다. 현재 검색 정답은 작은 합성 사례다. 다양한 실제 문서의 검색 평가와 사람의 주장 지원 평가를 더해야 한다. 구조와 source_id 검사는 사실성의 완전한 검증이 아니다.

## 공개일·재무·비용 규칙

- DART 접수일은 날짜만 제공하므로 `published_precision=date`를 보존하고 정확한 시각으로 가장하지 않는다. 사건일은 추정하지 않는다. 수집일은 별개다.
- 최신 정기보고서 기간을 목록에서 확인한다. 현재 재무 API가 기준일 이후 정정 접수번호를 반환하면 제외하고 당시 원문 복원 필요를 기록한다.
- 분기 손익은 `thstrm_amount`, 전년 동기는 `frmtrm_q_amount`로 비교한다. 누적값과 혼용하지 않는다. 연간 보고서는 Q4 단독이 아니라 연간 누적이다. KRW만 원→억원 환산한다.
- 비교값은 같은 보고서에 공개된 전년 값이라 원래 전년 발표와 다를 수 있다. 출처 공개일을 보존한다.
- 공시 원문 기본 2건/각 2500자 발췌이며 전체 문서를 읽었다고 표현하지 않는다. 뉴스는 제목·요약만 확보한다. 페이지/자료 상한에 따른 불완전성을 표시한다.
- 기존 LLM/도구/자료/근거/시간 상한 유지. 별도 HTTP 시도 20, 페이지 2, 뉴스 8, 공시 6. `FINANCE_DATA_*`로 조절한다. 캐시 TTL 1시간(기업코드 1일), 키 없는 해시 파일명에 응답 본문만 저장한다. 강제 갱신은 `FINANCE_DATA_CACHE_TTL=0`을 사용한다.
- `FINANCE_MAX_EMBEDDING_CALLS=200`, `FINANCE_MAX_OUTPUT_TOKENS=3000`도 조절한다. 로컬 임베딩 비용은 0이다. 전체 실행은 `run_live.py`가 시간 초과 프로세스를 종료한다.

## 다음 단계

실제 DART·뉴스 자료의 pgvector/Bedrock 결합 검증 완료. 실제 문서 검색/보고서 평가 확장 → 필요 시 의미 임베딩. DART·네이버 실키 조회는 세 종목에서 완료했다. 3단계는 FastAPI `/reports`, `/health`, 실행 ID/안전한 실패 분류/로그 보강이다. MCP/메모리/UI/Terraform은 이후 필요 시 추가한다.

## 공식 문서와 자료

- [DART 기업코드](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019018), [목록](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001), [원문](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019003), [전체 재무계정](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019020)
- [네이버 뉴스 API](https://developers.naver.com/docs/serviceapi/search/news/news.md): 제목·URL·description·pubDate 제공, 본문 API 아님. 일 25,000회는 문서 확인 당시 한도로 실제 계정/정책 확인 필요.
- [pgvector](https://github.com/pgvector/pgvector), [LangChain Bedrock](https://docs.langchain.com/oss/python/integrations/chat/bedrock)
- [삼성전자 2025 Q2](https://news.samsung.com/global/samsung-electronics-announces-second-quarter-2025-results), [SK하이닉스 2025 Q2](https://news.skhynix.com/en/sk-hynix-announces-2q25-financial-results/), [현대차 2025 Q2](https://www.hyundai.com/content/hyundai/worldwide/en/newsroom/detail/hyundai-motor-announces-2025-q2-business-results-0000000989.html)


## 실제 자료 + pgvector + Bedrock 통합 검증 — 2026-10-06

프로젝트 인증 설정과 전용 임시 PostgreSQL 16/pgvector DB로 세 종목을 실행했다. 이전 실제 API 조회의 유효한 캐시를 사용해 이번 HTTP 요청은 0회이며, 합성 응답이 아니다. 회사별 도구 7회/LLM 1회, 재시도 0회. 무료 로컬 해시 벡터를 사용했으며 유료 임베딩은 0회다.

| 종목 | 긍정/위험 항목(검토 후) | LLM 횟수 | 사용 토큰 |
|---|---|---:|---:|
| 삼성전자 | 1/1 | 1 | 11,837 |
| SK하이닉스 | 2/2 | 1 | 10,660 |
| 현대자동차 | 2/2 | 1 | 10,063 |

총 3회/32,560토큰. 결과는 `examples/step2_analysis/`의 JSON/Markdown, `validation_summary.json`, `review_notes.json`이다. `raw/`는 숫자 검사 후 수동 대조 전 보고서다. 삼성전자 초안의 새 수치 포함 주장 1개는 자동 제외했고, ETF 운용 이슈는 회사 위험과 관련이 약해 수동 제외했다. SK하이닉스 요약에 없는 대미 투자 세부 사항 및 현대차의 원인 추측도 줄였다. 비교 주장에 전년 출처를 추가하고 해석 표시를 보완했다. 수정에 LLM을 쓰지 않았다.

모든 최종 주요 주장에 존재하는 출처가 연결되며 Python 비교값 보존 및 숫자 목록 검사를 통과했다. 이는 전체 사실 검증이 아니다. 사람의 대조도 확보한 발췌 범위이며 뉴스 본문을 읽은 것은 아니다. 실제 자료 검색 순위의 정답 평가셋은 아직 작은 합성 검색 테스트와 구분하여 확장해야 한다.

`analysis_status`는 `not_run`(템플릿 해석 미실행), `supported`(근거 연결 항목 존재), `insufficient_evidence`(분석했으나 근거 부족), `filtered_out`(수치 검사로 항목 제외)을 구분한다. `supported`도 사실성 보증은 아니다. 이전 형식 JSON은 계속 읽을 수 있다.

설정된 DB가 실행 중이면 저장소 루트에서 다음 명령으로 통합 리포트를 만든다(실제 유료 호출 1회).

```powershell
$env:FINANCE_MAX_LLM_CALLS = '1'
$env:FINANCE_MAX_SECONDS = '120'
$env:FINANCE_BEDROCK_READ_TIMEOUT = '45'
powershell -ExecutionPolicy Bypass -File .\finance_agent\run_live.ps1 --mode live --company 005930 --as-of 2026-10-06 --search pgvector --model bedrock --init-db
```

테스트 때만 시간 상한 120초/응답 대기 45초/출력 2400토큰을 적용했다. 기본 전체 상한 30초와 응답 대기 30초는 유지한다. SDK 자동 재시도는 없으며 오류는 비밀값 없이 timeout/권한/요청 등 안전한 코드로 기록한다. 기존 localhost:5432와 설정은 바꾸지 않았고 임시 localhost:15432 DB는 테스트 종료 후 제거한다. 재실행은 본인 DB를 시작하고 `FINANCE_DATABASE_URL`을 설정해야 한다.
