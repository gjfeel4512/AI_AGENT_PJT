# AIagent_pjt — DART 공시 데이터 기반 AI 금융 리서치 에이전트 파이프라인

전체 설계 배경과 아키텍처는 claude.ai 프로젝트 문서(`infra-architecture.md`, `domain-candidates.md`)에 정리되어 있다. 이 저장소는 실제 인프라 코드와 파이프라인 코드가 쌓이는 작업 공간이다.

## 디렉터리 구조

```
AIagent_pjt/
  terraform/
    modules/          # 기능별 재사용 모듈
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
  airflow/
    dags/              # Airflow DAG 코드 — 예정
  agent/               # Agent 서비스 코드 (tool calling 등) — 예정
  docs/                # 로컬 참고 문서
```

## 지금까지 한 것

`terraform/modules/network`에 VPC, 퍼블릭/프라이빗 서브넷(2개 AZ), NAT Gateway, EKS/Kafka/벡터DB용 기본 보안그룹을 구성했다. `terraform/envs/dev`에서 이 모듈을 불러와 연결해뒀다.

## 실행 전 준비

1. Terraform 설치 (1.6 이상), AWS CLI 설치 및 자격증명 설정 (`aws configure` 또는 AWS_PROFILE 환경변수)
2. `terraform/envs/dev` 디렉터리에서 아래 순서로 실행

```
cd terraform/envs/dev
terraform init
terraform plan
terraform apply
```

3. 상태 파일(state)을 팀이 공유하려면 `provider.tf`의 S3 backend 주석을 해제하기 전에 상태 저장용 S3 버킷을 먼저 만들어야 한다 (지금은 로컬 상태 파일로 시작하는 구성).

## 다음 단계 (설계 문서 기준)

1. `terraform/modules/storage` — S3 버킷(bronze/silver/gold) + 라이프사이클 정책
2. `terraform/modules/eks` — EKS 클러스터, 노드그룹, IRSA
3. `terraform/modules/kafka` — MSK 클러스터, 토픽(`dart.filings.discovered` 등) 프로비저닝
4. Phase 0 파일럿 대상 업종/기업 선정 (아직 미정)
5. Airflow DAG 4종 설계를 실제 코드로 (`airflow/dags/`)
6. Agent 서비스 도구(search_filings, vector_search, calc_financial_ratio) 구현 (`agent/`)

팀 프로젝트 이름이 확정되면 `terraform/envs/*/variables.tf`의 `project_name` 기본값을 그 이름으로 바꾸는 걸 권장한다 (현재는 임시로 `aiagentpjt`).
