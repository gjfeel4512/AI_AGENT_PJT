# AI_AGENT_PJT — DART 공시 데이터 기반 AI 금융 리서치 에이전트 파이프라인

전체 설계 배경과 아키텍처는 claude.ai 프로젝트 문서(`infra-architecture.md`, `domain-candidates.md`)에 정리되어 있다. 이 저장소는 실제 인프라 코드와 파이프라인 코드가 쌓이는 작업 공간이다.

## 현재 단계: 로컬 개발 환경

AWS는 아직 사용할 수 없어서, 당분간은 Docker Compose로 로컬에 전체 스택을 띄워서 개발한다. 나중에 AWS를 쓸 수 있게 되면 이미 작성해둔 `terraform/` 코드로 옮겨간다. 로컬 구성요소와 이후 AWS 대응관계는 아래 표와 같다.

| 로컬(지금)              | AWS(나중에)         | 역할                          |
|--------------------------|----------------------|-------------------------------|
| MinIO                     | S3                    | Bronze 오브젝트 저장(원본 XML/ZIP) |
| Kafka(KRaft, 단일 브로커) | MSK                  | 이벤트 스트리밍                |
| Postgres + pgvector       | OpenSearch 또는 RDS(pgvector) | 상태 추적 + Silver/Gold 저장 |
| Airflow (Docker Compose)  | MWAA                 | 배치 스케줄링                 |
| (해당 없음, 로컬 컨테이너) | EKS                  | Agent 서비스, 워커 실행 환경  |

## 로컬 실행 방법

사전 준비: Docker Desktop 설치, 터미널에서 `docker --version` 확인.

1. `.env.example`을 복사해서 `.env`로 만들고 비밀번호 등 값을 채운다 (이미 만들어져 있다면 `DART_API_KEY=` 줄에 https://opendart.fss.or.kr 에서 발급받은 키를 채워넣는다). `AIRFLOW_FERNET_KEY`는 아래 명령으로 생성:
   ```
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
2. **(최초 1회, 중요) vector-db 스키마 재적용:** `vector-db`가 예전에 빈 스키마로 이미 한 번 떠서, 새로 추가한 `pipeline/db/schema.sql`이 자동 적용되지 않는다. 아래 순서로 볼륨을 한 번 재생성해야 한다(kafka_data/minio_data 등 다른 데이터는 그대로 유지됨):
   ```
   docker compose down
   docker volume rm dartline-local_vector_db_data
   ```
3. 스택 실행/재실행 (`_PIP_ADDITIONAL_REQUIREMENTS`가 Airflow 컨테이너 안에 kafka-python, psycopg2-binary를 설치하므로 최초 기동은 시간이 좀 더 걸릴 수 있음):
   ```
   docker compose up -d
   ```
4. 접속 확인
   - Airflow 웹 UI: http://localhost:8081 (계정은 `.env`의 AIRFLOW_ADMIN_USER/PASSWORD)
   - Kafka UI: http://localhost:8080
   - MinIO 콘솔: http://localhost:9001 (계정은 `.env`의 MINIO_ROOT_USER/PASSWORD)
   - 벡터DB(Postgres): `localhost:5433` (아무 Postgres 클라이언트로 접속해서 `companies`/`filings`/`document_chunks` 등 테이블 확인 가능)
5. Airflow UI에서 `dart_discover_filings` DAG을 찾아 수동 트리거(▶) 하면, 파일럿 기업들의 최근 3개년 공시를 조회해서 `filings` 테이블에 기록하고 Kafka `dart.filings.discovered` 토픽으로 발행한다. 같은 기간으로 다시 트리거해도 이미 기록된 공시는 중복 발행되지 않는다. Kafka UI(localhost:8080)의 Topics에서 발행된 메시지를 확인할 수 있다.
6. 종료: `docker compose down` (데이터까지 지우려면 `docker compose down -v`)

## 디렉터리 구조

```
AI_AGENT_PJT/
  docker-compose.yml   # 로컬 개발 스택 (Kafka, MinIO, pgvector, Airflow)
  .env.example          # 환경변수 템플릿 (DART_API_KEY 포함)
  pipeline/
    dart_client.py      # DART Open API 클라이언트
    kafka_producer.py   # Kafka producer 헬퍼
    db.py                # 벡터DB(Postgres+pgvector) 연결/upsert 헬퍼
    db/
      schema.sql          # DB 스키마 (companies/filings/document_chunks/financial_statements/financial_ratios)
    config/
      pilot_companies.py  # Phase 0 파일럿 대상 기업 목록 (편집 가능)
  airflow/
    dags/
      dart_discover_filings.py  # 공시 조회 -> DB 기록 -> Kafka 발행 DAG
  terraform/
    modules/          # 기능별 재사용 모듈 (AWS로 넘어갈 때 사용)
      network/         # VPC, 서브넷, 보안그룹 (완료)
      storage/         # S3 버킷 (bronze/silver/gold) — 예정
      kafka/           # MSK 클러스터, 토픽 — 예정
      eks/             # EKS 클러스터, 노드그룹 — 예정
      airflow/         # MWAA 관련 리소스 — 예정
      vector-db/       # OpenSearch 또는 RDS(pgvector) — 예정
      agent-service/   # Agent API용 ECR, IAM — 예정
    envs/
      dev/             # 개발 환경 (network 모듈 연결 완료)
      prod/            # 운영 환경 — 예정
  agent/               # Agent 서비스 코드 (tool calling 등) — 예정
```

## 데이터 스키마

상태 추적(파이프라인 진행 상황) + Silver(구조화 데이터) + Gold(임베딩·재무비율)를 `vector-db` Postgres 하나에 통합했다. 자세한 설계 배경은 claude.ai 프로젝트 문서 `infra-architecture.md` 3장 참고. 테이블 5개: `companies`(기업 마스터), `filings`(공시별 파이프라인 상태), `document_chunks`(텍스트 청크 + 임베딩 벡터), `financial_statements`(재무제표 원본), `financial_ratios`(사전 계산된 재무비율). 스키마와 upsert 로직은 로컬에 실제 Postgres+pgvector를 띄워 12개 항목(멱등성, 제약조건, 벡터 컬럼 저장/조회)을 검증했다.

## 지금까지 한 것

로컬 개발 스택(`docker-compose.yml`)을 구성하고 검증했다. DART Open API 클라이언트(`pipeline/dart_client.py`)와 Kafka producer 헬퍼, 데이터 스키마(`pipeline/db/schema.sql`, `pipeline/db.py`), 첫 Airflow DAG(`dart_discover_filings`)을 작성했다. DAG은 이제 발견한 공시를 DB에 먼저 기록하고, 신규 건만 Kafka로 발행한다(재실행해도 중복 발행 안 됨). `dart_client.py`의 파싱 로직과 `db.py`의 upsert 로직은 각각 합성 픽스처/실제 Postgres로 검증했다(실제 DART API 호출 자체는 아직 안 해봄 — 다음 단계). `terraform/modules/network`에는 VPC, 퍼블릭/프라이빗 서브넷(2개 AZ), NAT Gateway, EKS/Kafka/벡터DB용 기본 보안그룹을 미리 만들어뒀다 (AWS 전환 시 바로 사용).

## 다음 단계

1. `.env`에 실제 `DART_API_KEY` 입력, vector-db 볼륨 재생성 후 `docker compose up -d`로 재기동
2. Airflow UI에서 `dart_discover_filings` DAG 수동 트리거해서 실제 동작 확인 (발행/스킵 건수, 에러 여부, DB에 데이터 쌓였는지)
3. 다운스트림 워커(다운로드 → 파싱/청킹 → 임베딩) 개발
4. Agent 서비스(로컬 컨테이너로 우선 개발, `search_filings` / `vector_search` / `calc_financial_ratio` 도구)
5. AWS 사용 가능해지면 `terraform/`으로 전환

팀 프로젝트 이름이 확정되면 이 저장소 이름과 `terraform/envs/*/variables.tf`의 `project_name` 기본값을 그 이름으로 바꾸는 걸 권장한다 (현재는 저장소 이름을 그대로 `aiagentpjt`로 임시 사용 중).
