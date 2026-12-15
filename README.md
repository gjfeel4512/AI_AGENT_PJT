# AI_AGENT_PJT — DART 공시 데이터 기반 AI 금융 리서치 에이전트 파이프라인

전체 설계 배경과 아키텍처는 `docs/Infra architecture.md`에 정리되어 있다. 이 저장소는 실제 인프라 코드와 파이프라인 코드가 쌓이는 작업 공간이다.

## 현재 단계: 로컬 + AWS 병행

Airflow는 당분간 로컬 Docker Compose로 계속 쓰고(비용 없음, 기동 빠름), 재무 Agent/벡터DB/LLM은 AWS(EKS Fargate/RDS+pgvector/Bedrock)로 전환됐다 (`terraform/`, 2026-10-13). RDS는 VPC 프라이빗이라 로컬 PC에서 바로 접속이 안 되므로, 로컬 개발·테스트용 Postgres+pgvector는 그대로 유지한다. Kafka/MinIO와 공시 조회 DAG(`dart_discover_filings`)은 재무 Agent 작업에 안 쓰여서 제거했다(2026-10-14) — 공시 Agent를 맡는 사람이 생기면 새로 만들면 됨. 구성요소별 현재 위치:

| 구성요소                  | 위치                 | 역할                          |
|--------------------------|----------------------|-------------------------------|
| Postgres + pgvector       | 로컬(개발·테스트) + AWS RDS(배포) | 상태 추적 + Silver/Gold 저장 / Agent 캐시 |
| Airflow (Docker Compose)  | 로컬(Docker Compose)  | 배치 스케줄링                 |
| 재무 Agent                | AWS EKS(Fargate)      | Agent 서비스, LLM은 Bedrock Claude(Nova로도 전환 가능) |

## 로컬 실행 방법

사전 준비: Docker Desktop 설치, 터미널에서 `docker --version` 확인.

1. `.env`에 `DART_API_KEY=` 등 필요한 값을 채운다 (키는 https://opendart.fss.or.kr 에서 발급). `AIRFLOW_FERNET_KEY`는 아래 명령으로 생성:
   ```
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
2. **(최초 1회, 중요) vector-db 스키마 재적용:** `vector-db`가 예전에 빈 스키마로 이미 한 번 떠서, 새로 추가한 `pipeline/db/schema.sql`이 자동 적용되지 않는다. 아래 순서로 볼륨을 한 번 재생성해야 한다:
   ```
   docker compose down
   docker volume rm dartline-local_vector_db_data
   ```
3. 스택 실행/재실행 (`_PIP_ADDITIONAL_REQUIREMENTS`가 Airflow 컨테이너 안에 psycopg2-binary를 설치하므로 최초 기동은 시간이 좀 더 걸릴 수 있음). 기본 스택은 vector-db + Airflow만 뜬다:
   ```
   docker compose up -d
   ```
4. 접속 확인
   - Airflow 웹 UI: http://localhost:8081 (계정은 `.env`의 AIRFLOW_ADMIN_USER/PASSWORD)
   - 벡터DB(Postgres): `localhost:5433` (아무 Postgres 클라이언트로 접속해서 `agent_financial_cache`/`document_chunks` 등 테이블 확인 가능)
5. Airflow UI에서 `dart_financial_ratio_batch` DAG을 찾아 수동 트리거(▶) 하면, 파일럿 기업들의 DART 주요계정을 N개년치(기본 10) 조회해서 `agent_financial_cache`에 채운다. 재실행해도 안전(멱등) — 이미 캐시된 연도는 덮어쓰기만 한다.
6. 종료: `docker compose down` (데이터까지 지우려면 `docker compose down -v`)

## 디렉터리 구조

```
AI_AGENT_PJT/
  docker-compose.yml   # 로컬 개발 스택 (pgvector, Airflow)
  .env                 # 환경변수 (DART_API_KEY 포함, git에 안 올라감)
  pipeline/
    dart_client.py      # DART Open API 클라이언트
    db.py                # 벡터DB(Postgres+pgvector) 연결/upsert 헬퍼 + Agent 캐시 조회/저장
    db/
      schema.sql          # DB 스키마 (companies/filings/document_chunks/financial_statements/financial_ratios/agent_financial_cache)
    config/
      pilot_companies.py  # 파일럿 대상 기업 목록 (4개 업종 x 10개사, 편집 가능)
  airflow/
    dags/
      dart_financial_ratio_batch.py # 재무 Agent 전용: 파일럿 기업 DART 주요계정 N개년치를 agent_financial_cache에 미리 채우는 배치 DAG
  agent/                 # 재무 Agent (DART 조회/계산 tool calling, Ollama/Anthropic/Bedrock 중 선택)
  terraform/
    modules/          # 기능별 재사용 모듈
      network/         # VPC, 서브넷, 보안그룹 (완료)
      eks/             # EKS 클러스터(Fargate), OIDC/IRSA (완료)
      vector-db/       # RDS PostgreSQL + pgvector (완료)
      agent-service/   # Agent용 ECR, IRSA 역할 (완료)
      supervisor-service/ # Supervisor용 ECR, IRSA 역할, Secrets Manager
      alb-controller/  # AWS Load Balancer Controller
      cicd/            # GitHub Actions 배포용 설정
    envs/
      dev/             # 개발 환경 (위 모듈 전부 연결, us-west-1에 apply됨)
      prod/            # 운영 환경 — 예정
```

## 데이터 스키마

상태 추적(파이프라인 진행 상황) + Silver(구조화 데이터) + Gold(임베딩·재무비율)를 `vector-db` Postgres 하나에 통합했다. 자세한 설계 배경은 `docs/Infra architecture.md` 참고. 테이블 6개: `companies`(기업 마스터), `filings`(공시별 파이프라인 상태), `document_chunks`(텍스트 청크 + 임베딩 벡터), `financial_statements`(재무제표 원본), `financial_ratios`(사전 계산된 재무비율), `agent_financial_cache`(재무 Agent 전용 DART 조회 캐시).

## 지금까지 한 것

로컬 개발 스택(`docker-compose.yml`)과 AWS 인프라(`terraform/` — network/EKS/RDS/agent-service)를 둘 다 구성했다. 공시 파이프라인(공시 조회 DAG, Kafka, 다운로드/파싱/임베딩 워커)은 아직 없음 — 담당자가 생기면 새로 시작. 재무 Agent(`agent/`)는 DART 조회·재무비율 계산·업종 평균 비교·이상치 탐지(z-score+IsolationForest)·`vector_search` 도구와 Postgres 캐시(`agent_financial_cache`)까지 완성했고, LLM은 Bedrock Claude(2026-10-14, Nova에서 재전환 — `docs/Infra architecture.md` 10장 "정정" 참고)로 통일(Ollama/직접-Anthropic-API 어댑터는 남아있지만 현재 안 씀). 지금까지는 Agent가 요청 시점에 라이브로 캐시를 채우는 지연(lazy) 방식뿐이었는데, 2026-10-14에 두 번째 Airflow DAG(`dart_financial_ratio_batch`)을 추가해서 파일럿 40개사의 주요계정을 미리 N개년치 당겨 캐시를 채우는 배치 경로도 생겼다(로컬 docker-compose Airflow로 실제 트리거해서 동작 확인). EKS에 실제로 배포해서 Bedrock+RDS(최소권한 `agent_app` 롤)+DART API까지 엔드투엔드로 동작하는 것도 확인했다.

## 다음 단계

1. ~~공시 원문 다운로드/파싱 워커 개발~~ → 보류(2026-10-21). 실사용 중인 도구 5개는 전부 숫자 기반이라 "공시 본문 검색"이 필요했던 적이 없음 — 수요 생기면 재검토. `document_chunks.content`는 계속 빈 상태.
2. 공시팀 파이프라인과 재무 Agent 간 연동 방식 확정 — 다른 Agent/외부에서 부를 HTTP API는 `agent/api.py`(FastAPI: `/health`, `/ask`, `/financials`)로 추가됨
3. Fargate 파드 로그를 CloudWatch로 영구 보존 (지금은 Job 지우면 로그도 같이 사라짐)
4. EKS 퍼블릭 엔드포인트 접근 IP를 팀 실제 공인 IP로 제한 (`terraform/envs/dev/variables.tf`의 `eks_public_access_cidrs`, 코드는 준비됐고 기본값만 아직 전체 개방)

## 개인 기업 분석 에이전트

뉴스·공시 기반 기업 분석 에이전트는 [agents/ai_report_agent](agents/ai_report_agent/README.md)에 있습니다. 설치, 실행, 환경 설정, API 입력·출력은 해당 README를 참고하세요. 팀 공통 파이프라인과 별도로 실행합니다.
