# DartLine 인프라 아키텍처 설계

확정된 범위: DART 전체 상장사(약 2,700개사) × 전체 문서 종류(사업/반기/분기/감사보고서)

## 1. 데이터 볼륨 검증

회사당 연간 공시 건수는 사업보고서 1건, 반기보고서 1건, 분기보고서(1분기·3분기) 2건, 감사보고서 약 1.5건(연결·개별 평균)을 더해 총 5.5건으로 계산된다. 여기에 2,700개사를 곱하면 1년치 문서량은 약 14,850건이고, 통상 재무 분석에 쓰이는 최근 3개년 기준으로는 약 44,550건에 이른다. 문서 하나를 평균 40개 청크(의미 단위 조각)로 쪼갠다고 가정하면 임베딩 대상은 약 178만 개 청크가 된다. 이 정도 규모면 로컬에서 순차 처리하는 스크립트로는 감당이 안 되고, 병렬 처리와 재시도, 상태 추적이 가능한 진짜 파이프라인이 필요하다는 앞선 판단이 숫자로도 확인된다.

## 2. 전체 데이터 흐름

수집(Collector) → 스트리밍 이벤트 발행(Kafka) → 파싱/청킹 워커 → 임베딩 워커 → 저장(S3 + 벡터DB) → Agent 서비스가 저장된 데이터를 조회하며 응답하는 구조다. 배치성 스케줄링(신규 공시가 있는지 확인하는 주기 작업)은 Airflow가 맡고, 그 배치가 촉발한 개별 문서 단위의 처리(다운로드·파싱·임베딩)는 Kafka를 통한 이벤트 기반 워커들이 병렬로 처리한다. 이렇게 나누는 이유는, "오늘 새로 올라온 공시가 있는지 확인"은 시간 기반 배치가 자연스럽고, "수만 건의 문서를 개별적으로 다운로드하고 파싱하는 작업"은 메시지 큐로 워커를 여러 개 띄워 병렬화하는 쪽이 훨씬 효율적이기 때문이다. GoldLine에서 썼던 Bronze/Silver/Gold 레이어 구조를 그대로 이어간다.

Bronze 레이어는 DART에서 받은 원본 그대로(XML/HTML, ZIP)를 S3에 저장하는 단계로, 나중에 파싱 로직을 고치더라도 원본부터 다시 처리할 수 있게 하는 안전망 역할을 한다. Silver 레이어는 파싱을 거쳐 청크 단위 텍스트와 재무제표 표를 구조화된 형태(Parquet)로 저장하는 단계다. Gold 레이어는 임베딩 벡터와 사전 계산된 재무비율처럼 Agent가 바로 조회해 쓸 수 있는 최종 형태를 담는다.

## 3. Kafka 설계

토픽은 파이프라인 단계별로 나눈다.

```
dart.filings.discovered   # Collector가 신규 공시를 찾으면 발행 (기업코드, 보고서유형, 접수번호)
dart.filings.downloaded   # 원문 다운로드 완료, Bronze 저장 위치 포함
dart.filings.parsed       # 파싱·청킹 완료, Silver 저장 위치 포함
dart.filings.embedded     # 임베딩 완료, Gold 저장 위치 포함
dart.filings.failed       # 각 단계 실패 건 (재처리용 DLQ 성격)
```

각 토픽 뒤에 붙는 컨슈머 그룹이 곧 워커 풀이다. 예를 들어 `dart.filings.discovered`를 구독하는 downloader 워커를 여러 개 띄우면 다운로드가 병렬로 진행되고, 특정 기업의 서버 응답이 느려도 전체가 멈추지 않는다. 파티션 수는 초기엔 기업코드를 키로 해시 파티셔닝해서 6~12개 정도로 시작하고, 처리 지연이 보이면 늘리는 방식을 권장한다. 실패 이벤트는 별도 토픽으로 모아 재처리 배치가 주기적으로 훑도록 한다.

## 4. Airflow 설계

DAG은 네 개로 나눈다. 첫째, `dart_discover_filings`는 매일 또는 주기적으로 DART의 기업 목록·공시 목록 API를 호출해 신규/정정 공시를 찾아 Kafka로 발행하는 배치 DAG이다. 둘째, `dart_backfill_historical`은 최초 1회(또는 대상 범위 확장 시) 최근 3개년치 과거 공시를 일괄로 큐에 넣는 백필용 DAG으로, 평소 스케줄에는 없고 수동 트리거로 운영한다. 셋째, `dart_financial_ratio_batch`는 Silver 레이어에 쌓인 구조화 재무제표에서 주요 비율(영업이익률, ROE, 부채비율 등)을 미리 계산해 Gold 레이어에 적재하는 배치로, Agent가 매 질문마다 재계산하지 않고 캐시된 값을 우선 조회하게 해 응답 속도와 정확도를 동시에 확보한다. 넷째, `dart_pipeline_health_check`는 실패 토픽 적재량, 임베딩 지연 시간 등을 점검해 이상 징후를 알리는 운영용 DAG이다. 다운로드·파싱·임베딩처럼 문서 단위로 쪼개 병렬 처리해야 하는 작업은 Airflow가 아니라 앞서 설명한 Kafka 컨슈머 워커가 상시 실행 형태로 처리한다는 점이 핵심이다.

**`dart_financial_ratio_batch` 구현 상태 (2026-10-14)**: 위 설계는 Silver(MinIO 구조화 재무제표) -> Gold(비율) 배치를 가정했는데, 실제로 구현된 재무 Agent는 MinIO를 거치지 않고 DART 주요계정을 Postgres `agent_financial_cache`에 바로 캐시하는 구조다(`agent/financial/dart_financials.py`). 비율은 캐시된 원본 계정값으로 Agent가 그때그때 계산해도 순수 나눗셈이라 충분히 빨라서, 비율까지 미리 구워두진 않는다 — 대신 `airflow/dags/dart_financial_ratio_batch.py`가 "느리고 비싼 부분"인 DART 호출만 파일럿 40개사 x N개년(기본 10)치로 미리 당겨 캐시를 채운다. Phase 0 패턴대로 `schedule=None`(수동 트리거)이고, 로컬 docker-compose Airflow에서 실제 트리거해서 `agent_financial_cache`에 써지는 것까지 확인됨. Airflow 컨테이너가 `agent/`를 추가로 볼륨 마운트해야 해서 `docker-compose.yml`의 `airflow-webserver`/`airflow-scheduler`에 `./agent:/opt/airflow/dags/agent`를 추가함.

## 5. Terraform / AWS 인프라

리소스는 기능별로 모듈화한다.

```
terraform/
  modules/
    network/         # VPC, 서브넷, 보안그룹
    storage/          # S3 버킷(bronze/silver/gold), 라이프사이클 정책
    kafka/             # MSK(Managed Streaming for Kafka) 클러스터, 토픽 프로비저닝
    eks/                # EKS 클러스터, 노드그룹, IRSA(파드별 IAM 권한)
    airflow/           # MWAA 또는 self-hosted Airflow 관련 리소스
    vector-db/         # OpenSearch 또는 RDS(pgvector) 클러스터
    agent-service/    # Agent API용 ECR 리포지토리, k8s 배포 관련 IAM
  envs/
    dev/
    prod/
```

k8s는 EKS로 가는 것을 권장한다. 기존에 ECS Fargate 경험이 이미 있는 상태에서, 이 프로젝트 설명 자체가 "Kubernetes 기반" 플랫폼을 표방하고 있으니 k8s 운영 경험을 새로 보여주는 쪽이 포트폴리오 관점에서 더 유리하다. Kafka는 처음부터 직접 운영하는 대신 MSK(관리형 서비스)로 시작해 인프라 관리 부담을 줄이고, 대신 토픽 설계·컨슈머 오토스케일링 같은 애플리케이션 레벨에 시간을 쓰는 편이 완성도에 유리하다. Airflow도 마찬가지로 처음엔 MWAA(관리형)로 시작하고, 만약 "직접 컨테이너 기반으로 운영해본 경험"을 어필하고 싶다면 이후 단계에서 self-hosted로 전환하는 옵션을 남겨둔다.

벡터 DB는 OpenSearch(AWS 관리형, k-NN 벡터 검색 지원)와 RDS 기반 pgvector 두 가지를 후보로 둔다. 178만 개 청크 규모라면 OpenSearch 쪽이 검색 성능과 운영 편의성에서 유리하고, 비용을 더 아끼고 싶다면 pgvector로 시작해 파일럿 단계에서 성능을 검증한 뒤 결정하는 것도 방법이다.

## 6. Agent 서비스

Agent는 EKS 위 Deployment로 올리고, API 엔드포인트를 통해 질의를 받는다. 도구는 세 가지로 시작한다. `search_filings(company, report_type, year)`는 DART 메타데이터 기준으로 특정 공시를 찾는 도구이고, `vector_search(query)`는 Gold 레이어의 임베딩에서 의미 기반 검색을 수행하는 도구이며, `calc_financial_ratio(company, ratio_type, years)`는 사전 계산된 재무비율을 조회하거나 필요시 즉석 계산하는 도구다. "A사와 B사의 최근 3개년 영업이익률을 비교해줘" 같은 질문은 이 세 도구를 순서대로 또는 병렬로 호출하는 멀티스텝 툴콜링으로 처리된다.

## 7. 모니터링과 비용

CloudWatch로 기본적인 인프라 지표(EKS 노드 상태, MSK 컨슈머 랙, Airflow DAG 성공률)를 모니터링하고, 여유가 되면 Prometheus/Grafana를 k8s에 얹어 Kafka 컨슈머 랙이나 임베딩 처리량 같은 애플리케이션 레벨 지표까지 보여주면 발표 자료로도 활용도가 높다. 비용 관점에서는 178만 개 청크 임베딩이 가장 큰 변수이므로, 임베딩 모델은 비용 효율이 좋은 모델로 선택하고 배치로 묶어 호출하는 것이 중요하다.

## 8. 단계별 로드맵 (완성도 리스크 관리)

전체 상장사·전체 문서 종류로 최종 목표를 잡되, 구현은 단계적으로 진행할 것을 권장한다. Phase 0는 파일럿 단계로, 특정 업종 10~20개사·사업보고서만으로 전체 파이프라인(수집→Kafka→파싱→임베딩→Agent 응답)을 얇게라도 끝까지 관통시켜 동작을 검증한다. Phase 1은 스케일 업 단계로, 대상을 2,700개사·전체 문서 종류로 넓히며 Kafka 컨슈머 오토스케일링과 Airflow 백필 DAG을 실제로 돌려본다. Phase 2는 Agent 고도화 단계로, 멀티스텝 툴콜링 시나리오를 다양화하고 재무비율 계산 정확도를 검증한다. Phase 3는 발표 준비 단계로, 대시보드와 비용 최적화, 문서화를 마무리한다. 이렇게 나누는 이유는, 최종 목표(전체 상장사)를 "설계에는 반영하되 처음부터 그 규모로 구현하지 않는" 것이 일정 리스크를 줄이면서도 "전체 상장사를 커버하는 아키텍처를 설계했다"는 포트폴리오 주장은 그대로 유지할 수 있기 때문이다.

## 9. 개인 기여 매핑 (포트폴리오 어필용)

인프라 컴포넌트별로 담당 범위를 나눠 말할 수 있도록 정리하면 다음과 같다. DART API 연동과 Collector 로직, Kafka 토픽 설계와 컨슈머 워커, Airflow DAG 4종 설계, Terraform 모듈화(네트워크/스토리지/EKS/MSK/Airflow/벡터DB), Agent 도구 설계와 EKS 배포. 실제 팀 구성과 역할 분담이 정해지면 이 목록을 기준으로 각자 맡은 부분을 구체적으로 기록해두는 것을 권장한다.

## 다음 결정 사항

1. 팀 프로젝트 이름 최종 확정 (DartLine 추천)
2. ~~벡터 DB 선택~~ → **결정: pgvector(RDS PostgreSQL)**. 재무 Agent가 `agent_financial_cache` 테이블로 실사용 중 — OpenSearch는 채택 안 함(비용·용도 모두 과함).
3. Airflow 운영 방식 — **결정: 1차 AWS 전환 범위에서 제외, 로컬 docker-compose 유지.** MWAA는 추후 별도 전환.
4. ~~Phase 0 파일럿 대상 업종/기업 선정~~ → **결정: IT·자동차·2차전지·금융 4개 업종 x 10개 = 40개 종목** (`pipeline/config/pilot_companies.py`).

## 10. 1차 AWS 전환 계획 (2026-10-13)

재무 Agent 파트만 우선 AWS로 옮긴다. Kafka/MinIO/Airflow는 이번 범위에 포함하지 않고 로컬에 그대로 둔다.

### 범위
- **리전: us-west-1(N. California)** — 팀 결정. EKS·Bedrock(bedrock-runtime) 둘 다 이 리전에서 지원됨.
- **재무 Agent**: EKS(Fargate 프로파일, 수업/팀 요구사항으로 EKS 고정) 위 Deployment로 컨테이너 배포, LLM은 Bedrock(Claude Sonnet 5)으로 전환
- **벡터DB**: RDS PostgreSQL(db.t4g.micro, Single-AZ) + pgvector, 기존 `terraform/modules/network`의 `vector_db` 보안그룹/프라이빗 서브넷에 배치
- **시크릿**: DART_API_KEY, RDS 마스터 비밀번호는 Secrets Manager + IRSA로 — `.tfvars`/평문 env 금지
- AWS 계정: 수업/학교 제공 크레딧 계정(827913617635) — pricing:GetProducts 등 일부 권한이 이미 막혀 있는 잠금 계정이라, 이번 설계도 그 전제로 짰다

### 네트워크 모듈에 필요한 수정 (기존 코드, 아직 안 고침)
- `terraform/modules/network/main.tf:175-181` — OpenSearch용 443 인그레스 규칙은 죽은 코드, 삭제 필요(OpenSearch 안 씀)
- `vector_db` SG의 5432 인그레스가 지금 커스텀 `eks_cluster` SG를 참조하는데, **순수 Fargate 클러스터는 이 SG를 안 쓰고 EKS가 자동 생성하는 cluster security group을 쓴다.** EKS 모듈에서 그 SG id를 가져와 별도 `aws_security_group_rule`로 다시 걸어야 함(순환 의존성 피하려고 network 모듈 안에서는 안 함)

### 실제 확인 결과 (2026-10-13, CLI로 직접 검증)
- **계정 정책 확인**: `DE-AI-Resource-Isolation-Policy`는 리소스별 격리가 아니라 **서비스 단위 광범위 허용(ec2/eks/rds/bedrock/iam/sts 등 `*`) + 리전 10개 제한**. `us-west-1` 포함. `iam:CreateOpenIDConnectProvider` 등 IRSA 필요 권한 전부 허용됨 — **IRSA는 블로커 아님.**
- 이 계정은 **반 전체가 공유**하는 계정이라 IAM이 팀/학생별로 리소스를 막아주지 않음 — 다른 팀 리소스와 안 겹치게 네이밍/태깅(`project_name=financeagent` 등) 꼭 지킬 것.
- **🚫 실제 블로커 발견: Claude(Anthropic) 계열은 이 계정에서 호출 자체가 막힌다.** `aws bedrock-runtime invoke-model`로 `us.anthropic.claude-sonnet-5` 직접 호출 시 `AccessDeniedException: ... aws-marketplace:ViewSubscriptions, aws-marketplace:Subscribe` 에러. 정책에 `aws-marketplace:*`가 없어서, Anthropic처럼 AWS Marketplace 구독이 필요한 3rd-party 모델은 전부 호출 불가. **관리자가 정책에 marketplace 권한을 추가해주지 않는 한 Claude-on-Bedrock은 이 계정에서 못 쓴다.**
- **✅ 대안으로 Amazon 자체 모델(Nova)은 실제로 됨**: `us.amazon.nova-lite-v1:0`을 실제로 호출해서 정상 응답 받음(1st-party 모델이라 marketplace 구독 불필요). `us.amazon.nova-pro-v1:0`도 같은 이유로 될 것으로 예상(미검증, 더 비싸고 품질 높은 상위 모델).
- **결정 필요**: (a) 강사/관리자에게 `aws-marketplace:ViewSubscriptions`/`Subscribe` 권한 추가를 요청해서 Claude를 계속 쓸지, (b) 지금 당장 되는 **Nova Lite/Pro로 전환**할지. 전자는 응답을 기다려야 하고, 후자는 바로 가능하지만 `agent/llm_bedrock.py` 어댑터를 Nova의 Converse API 응답 형식에 맞춰 짜야 함(Claude와 메시지 포맷이 다름).

**정정 (2026-10-14)**: 위 블로커가 더는 재현되지 않는다. `agent-service` IAM 역할로 `us.anthropic.claude-haiku-4-5-20251001-v1:0`을 직접 invoke해서 정상 응답 받음 — marketplace 권한 없이 단순 `bedrock:InvokeModel` 리소스 허용만으로 됨(계정 쪼이 그 사이 marketplace 구독을 완료한 것으로 추정, 정확한 경위는 확인 안 함). 당시 호출이 막혔던 건 실제로 계정 레벨 제약이었지만, 지금 돌이켜보면 agent-service의 IAM 정책에도 Claude ARN을 애초에 넣은 적이 없었어서 그 둘이 섞여서 "Claude는 못 쓴다"로 결론났던 것 — 재검증 후 Claude로 전환함(`terraform/envs/dev/main.tf`에서 모델 허용 목록 명시).
- Secrets Store CSI driver는 Fargate 미지원(DaemonSet 기반) → 앱 코드에서 IRSA + Secrets Manager SDK 직접 호출로 가야 함
- **확정(모델 카드로 확인됨): Claude Sonnet 5는 in-region 직접 호출 자체가 없다.** 반드시 inference profile `us.anthropic.claude-sonnet-5`(Geo: US, 목적지 리전 us-east-1/us-east-2/us-west-1/us-west-2 중 하나로 라우팅됨)로만 호출 가능. IAM 정책 리소스는 inference profile ARN(`arn:aws:bedrock:us-west-1:<account-id>:inference-profile/us.anthropic.claude-sonnet-5`) + 목적지 리전들의 foundation-model ARN을 같이 허용해야 함. us-west-1이 소스 리전이어도 실제 추론은 다른 US 리전에서 일어날 수 있다는 뜻 — 데이터가 리전 밖(비-US)으로는 안 나가지만 "정확히 us-west-1에서만 처리"는 아님. 엄격한 리전 고정이 필요하면 이 자체가 재검토 대상.
- RDS: `storage_encrypted=true`, `manage_master_user_password=true`, `publicly_accessible=false`, SSL 강제 — 기본값들이 전부 반대 방향이라 명시적으로 켜야 함
- Terraform state: 지금 S3 백엔드가 주석 처리돼 있음(`provider.tf`) — 첫 apply 전에 암호화+버저닝된 S3 백엔드로 전환
- ~~EKS API 엔드포인트 기본값은 public + `0.0.0.0/0` — 팀 IP로 `public_access_cidrs` 제한 권장~~ → `modules/eks`에 `public_access_cidrs` 변수 추가 완료(기본값은 아직 `0.0.0.0/0` 그대로, 팀원 공인 IP 확정되면 `envs/dev/variables.tf`의 `eks_public_access_cidrs`만 좁히면 됨 — 코드는 준비됐고 실제 IP 입력만 남음)
- Fargate 프로파일은 `default` 네임스페이스가 아니라 전용 네임스페이스(예: `agent`)로
- **us-west-1 전용 제약**: AZ가 2개뿐이고(a, c), 그중 AZ-ID `usw1-az2`는 EKS 클러스터 서브넷으로 못 씀(계정마다 letter↔AZ-ID 매핑이 달라 사전에 어떤 letter가 걸릴지 모름) — `terraform/modules/network/variables.tf`의 `azs` 기본값을 `["us-west-1a", "us-west-1c"]`로 바꿔둠. apply 시 `UnsupportedAvailabilityZoneException`이 나면 조합을 바꿀 것.

### 보안 리뷰 결과 (2026-10-13, 커밋 자동 리뷰 - 전부 해결)
- ✅ **EKS 퍼블릭 엔드포인트 전체 개방** — `public_access_cidrs` 변수 추가(기본값 변경은 팀 IP 확정 후).
- ✅ **agent-service IRSA 역할이 RDS 마스터 계정 시크릿을 그대로 읽던 문제 — 해결.** `modules/vector-db`에 `agent_app` 전용 비밀번호/시크릿(`aws_secretsmanager_secret.agent_app`)을 추가하고, `agent-service`의 IAM 정책 `Resource`를 마스터 시크릿에서 이 시크릿으로 교체. EKS 클러스터(Fargate) 안에서 1회성 `k8s/bootstrap-agent-db-job.yaml` Job(psql)으로 `agent_financial_cache` 테이블 생성 + `agent_app` 롤 생성 + `GRANT SELECT, INSERT, UPDATE`(DELETE는 안 줌, 캐시 로직에 안 필요)까지 실행 완료, 검증(SELECT/INSERT/UPDATE 성공, DELETE는 권한거부로 막힘 확인)하고 Job/Secret 정리함. `pipeline/db.py`의 `_connect()`는 `VECTOR_DB_SECRET_ARN` 환경변수가 있으면 Secrets Manager에서 자격증명을 읽음(EKS용), 없으면 기존 env var 방식(로컬 docker-compose 안 깨짐).
- ⚠️ **실행 중 발견한 추가 이슈(보안 리뷰는 아니었지만 적어둠): Fargate-only EKS 클러스터는 CoreDNS용 Fargate 프로필이 없으면 클러스터 안 DNS 자체가 안 된다.** 기본 `default`/`agent` 네임스페이스만 매칭하는 Fargate 프로필로는 `kube-system`의 CoreDNS 파드가 영원히 `Pending`으로 멈춤(스케줄할 데가 없음) → RDS 호스트명도 못 찾음. `modules/eks`에 `kube-system`을 매칭하는 별도 Fargate 프로필(`aws_eks_fargate_profile.kube_system`)을 추가해서 해결(기존 프로필의 selector는 ForceNew라 분리). 참고: 이미 Pending으로 떠 있던 CoreDNS 파드는 프로필을 추가해도 재스케줄 안 됨(Fargate 스케줄링은 파드 생성 시점에만 적용) — `kubectl delete pod -n kube-system -l k8s-app=kube-dns`로 재생성해야 새 프로필을 탄다.

### 비용 추정 (주의: 이 계정은 Pricing API 권한이 막혀 있어 실시간 조회 불가 — 일반 공개 요금 기준 어림값, 콘솔/Pricing Calculator로 재확인 필요)
상시 가동(24/7) 기준 월 **$135~150** 선. EKS 컨트롤플레인 고정비($73/월)가 가장 큰 비중이라, **수업 세션 사이에 EKS를 destroy/재생성하는 것이 제일 효과적인 비용 절감 레버**다(RDS도 7일 이내는 stop 가능, 그 이상은 재시작 필요).

| 항목 | 월 추정 | 비고 |
|---|---|---|
| EKS 컨트롤플레인 | ~$73 | 리전 무관 고정 |
| Fargate(Agent pod 1개, 상시) | ~$8-12 | 사용 패턴 보고 scale-to-0 고려 |
| RDS db.t4g.micro + 스토리지 | ~$15-18 | 세션 사이 stop 가능 |
| NAT Gateway(기존 스캐폴딩) | ~$32 | Bedrock은 VPC 엔드포인트 대신 NAT로(더 저렴) |
| Bedrock(Nova Lite, 소규모 테스트) | 사용량 기반, ~$1-5 | Claude보다 1st-party라 더 저렴한 편. 막히면 Sonnet 5 기준 ~$5-15로 재추정 |
| ECR + Secrets Manager | ~$2 | |

### 체크리스트 (2026-10-13 갱신)

**완료**
- ~~AWS 자격증명/리전 고정~~ (계정 827913617635, us-west-1)
- ~~IRSA 권한 확인~~, ~~Bedrock 모델 액세스 확인~~ (2026-10-13엔 Claude가 marketplace로 막혀 Nova로 전환했으나, 2026-10-14 재검증 후 Claude로 다시 전환 — 위 "정정" 참고)
- ~~Terraform S3 백엔드, network/eks/vector-db/agent-service 모듈~~, ~~agent Dockerfile + ECR 푸시~~, ~~agent/llm_bedrock.py~~
- ~~terraform apply + EKS 엔드투엔드 테스트~~ (Bedrock+RDS+DART 전부 거쳐서 정상 응답 확인)
- ~~RDS 최소권한 `agent_app` 롤 분리~~, ~~DART_API_KEY를 Secrets Manager+IRSA로 이전~~
- ~~DART API 재시도/백오프~~, ~~Agent 구조화 로깅~~
- ~~파일럿 기업 중 지주회사(SK스퀘어) 교체 + 캐시 잔여 데이터 삭제~~
- ~~금융 섹터 10개 지주사 여부 확인~~ (operating_margin/net_margin만 None, ROE 등은 정상 — 안전한 실패모드라 교체 불필요)

**완료 (추가)**
- ~~Fargate 파드 로그를 CloudWatch로 영구 보존~~ — `k8s/fargate-logging.yaml`(aws-observability 네임스페이스 + aws-logging ConfigMap) + `fargate_pod_execution` role에 CloudWatch Logs 권한. 로그 그룹 `/financeagent-dev/fargate`에 실제로 쌓이는 것 확인함(2026-10-13).

### EKS를 destroy했다가 다시 올릴 때마다 해야 하는 것 (2026-10-19 끝→10-20 복구로 검증한 전체 순서)
EKS를 세션 종료 시 `terraform destroy -target=module.eks -target=aws_security_group_rule.agent_api_from_alb`로 내리는 게 제일 효과적인 비용 절감 레버다(RDS/ECR/네트워크/alb-controller IRSA·SG는 안 건드림, ~10-15분 소요 재생성). ALB는 EKS보다 먼저 `kubectl delete ingress agent-api -n agent`로 지워서 컨트롤러가 깨끗하게 지우게 할 것 — 클러스터를 먼저 지우면 ALB가 고아로 남아 계속 과금될 수 있음. RDS는 7일 이내면 `aws rds stop-db-instance`로도 stop 가능.

**복구 순서(순서 중요, 저장소 루트에서 실행 — PowerShell/bash 둘 다 되는 한 줄짜리 명령으로 씀):**

> 처음에 bash식 `cd ... && ...`/`\` 줄바꿈으로 썼다가 PowerShell에서 디렉터리가 안 돌아오는 문제와
> 파서 에러가 났음(2026-10-20) — terraform은 `-chdir`로 디렉터리 자체를 안 옮기게, helm은 한 줄로 바꿔서 고침.

```bash
# 0. RDS 재시작 (stop 상태였다면)
aws rds start-db-instance --db-instance-identifier financeagent-dev-vector-db

# 1. EKS 재생성 (저장소 루트 유지한 채로 - cd 안 씀)
terraform -chdir=terraform/envs/dev apply

# 2. kubeconfig 갱신 — 재생성마다 필수. 새 클러스터는 endpoint 자체가 바뀌어서, 이전 kubeconfig로는
#    "no such host"로 실패한다(옛 클러스터 주소가 아예 사라졌으므로)
aws eks update-kubeconfig --region us-west-1 --name financeagent-dev-eks

# 3. 네임스페이스/IRSA ServiceAccount/로깅 — Terraform이 관리 안 하는 클러스터 내부 리소스라 매번 다시 적용
kubectl apply -f k8s/agent-namespace.yaml -f k8s/agent-serviceaccount.yaml
kubectl apply -f k8s/fargate-logging.yaml

# 4. CoreDNS 재시작 — Fargate 프로필이 클러스터 생성과 거의 동시에 만들어져서, 최초 CoreDNS
#    파드가 그 프로필을 못 타고 Pending으로 멈추는 게 매번 재현됨
kubectl rollout restart deployment coredns -n kube-system

# 5. AWS Load Balancer Controller 재설치 — Helm 릴리스가 클러스터 "안"에 있어서 클러스터를
#    지우면 같이 사라짐(Terraform이 관리하는 건 IRSA 역할/보안그룹뿐, 컨트롤러 자체는 아님)
kubectl apply -f k8s/alb-controller-serviceaccount.yaml
helm repo add eks https://aws.github.io/eks-charts
helm install aws-load-balancer-controller eks/aws-load-balancer-controller -n kube-system --set clusterName=financeagent-dev-eks --set serviceAccount.create=false --set serviceAccount.name=aws-load-balancer-controller --set region=us-west-1 --set vpcId=vpc-002def4bb8162cd7c

# 6. agent-api 배포 + ALB 노출 — ALB 컨트롤러 파드가 아직 Pending이면 Service 생성이
#    "no endpoints available for service aws-load-balancer-webhook-service" 에러로 실패한다.
#    컨트롤러 파드가 1/1 Running 될 때까지 기다린 뒤 다시 apply하면 됨(Deployment는 이미 성공한 채 유지됨)
kubectl apply -f k8s/agent-api-deployment.yaml
kubectl apply -f k8s/agent-api-ingress.yaml
```
**2026-10-20, 이 순서 그대로 전부 실행해서 끝까지 검증함** — CoreDNS Pending(문제 ①) 재현 확인 후 재시작으로 해결, ALB 컨트롤러 Pending 때 Service 적용이 webhook 에러로 실패하는 것도 재현한 뒤 대기 후 재적용으로 해결, 새 ALB(`k8s-agent-agentapi-a453553e05-2083489262...`)로 `/health`·`/financials` 실제 호출까지 200 확인. **ALB 호스트명은 재생성마다 바뀐다** — 코드/문서에 하드코딩하지 말고 그때그때 `kubectl get ingress -n agent agent-api`로 확인할 것.
`k8s/bootstrap-agent-db-*.yaml`(스키마 최초 세팅)은 RDS를 destroy가 아니라 stop만 했다면 데이터가 그대로 있어서 다시 안 돌려도 됨. `k8s/rds-relay-pod.yaml`은 DB를 로컬 GUI(DBeaver 등)로 보고 싶을 때만 추가로 적용.

**미착수 (다음에 할 것)**
- ~~재무 Agent를 어떻게 노출할지 결정~~ → **HTTP API로 구현 완료(2026-10-16)**. `agent/api.py`(`POST /ask`, `GET /health`) + `k8s/agent-api-deployment.yaml`(Deployment+Service, ClusterIP). 질문-답변은 호출한 쪽이 답을 바로 받아야 하는 동기 호출이라 큐(Kafka)보다 HTTP가 맞다고 판단 - 실제 EKS에 배포해서 같은 클러스터 안 다른 파드에서 서비스 DNS(`agent-api.agent.svc.cluster.local:8010`)로 호출되는 것까지 확인함. **주의: Job과 달리 Deployment는 상시 가동이라 계속 비용이 든다** - 안 쓸 때는 `kubectl delete -f k8s/agent-api-deployment.yaml`로 내릴 것
- ~~다른 Agent/외부에서 클러스터 밖에서도 호출 가능하게~~ → **ALB로 구현 완료(2026-10-16)**. `terraform/modules/alb-controller/`(AWS Load Balancer Controller용 IRSA + ALB 전용 보안그룹, 팀 IP만 허용) + Helm으로 컨트롤러 설치(`kube-system`) + `k8s/agent-api-ingress.yaml`(Ingress, scheme=internet-facing, target-type=ip). 실제 공개 ALB URL로 `/health`·`/ask` 둘 다 정상 응답 확인함. **삽질 기록**: Fargate 파드는 EKS 자동생성 `cluster_security_group_id`에 속하는데 ALB SG에서의 인바운드가 기본적으로 없어서 처음엔 `Target.Timeout`으로 실패 — `aws_security_group_rule`을 root(`envs/dev/main.tf`)에 추가해서 해결(eks/alb_controller 모듈을 서로 참조시키면 순환 의존성이 생겨서 root에 둠). 그다음엔 기본 헬스체크 경로(`/`)가 404라 `Target.ResponseCodeMismatch` — `alb.ingress.kubernetes.io/healthcheck-path: /health` 추가해서 해결. **주의: ALB도 상시 가동 비용**(~$16-20/월 + 데이터처리) - 안 쓸 때는 `kubectl delete -f k8s/agent-api-ingress.yaml`로 내릴 것(ALB 삭제됨, Ingress만 다시 apply하면 재생성)
- 이상치 탐지를 z-score에서 IsolationForest로 교체 — 업종당 피어가 지금 최대 9개뿐이고 지표도 1개 스칼라라 트리 모델을 쓸 이유가 없음. 피어를 수십~수백 개로 늘리고 여러 재무비율을 동시에 벡터로 넣을 때(마진+부채비율+성장률 조합 이상 탐지) 다시 검토
- (전체 상장사 확장 시) `dart_financial_ratio_batch`의 순차 for문을 병렬 처리로 교체 — Airflow dynamic task mapping(`.expand()`) 또는 Kafka 컨슈머 워커 패턴. 지금은 파일럿 40개사(그마저도 변경 감지로 추려진 소수만)라 순차로 충분하지만, 2,700개사 이상으로 늘면 한 회사가 느려지거나 실패할 때 전체가 막힘
- (전체 상장사 확장 시) S3/MinIO Bronze 레이어 재도입 — 지금은 DART 응답을 파싱한 결과만 `agent_financial_cache`에 저장해서, 계정 매핑(ACCOUNT_ALIASES) 버그나 새 계정 추가 시 DART를 전부 다시 호출해야 함. 원본 JSON을 `corp_code`/`bsns_year`별로 S3에 쌓아두면 재처리가 DART 재호출 없이 가능. 파일럿 규모(40개사)에서는 재호출 비용이 싸서 당장은 생략
- EKS 반영(`kubectl apply`/Job 트리거) 자동화 — CI/CD(2026-10-16, `.github/workflows/`) 중 ECR 이미지 빌드/푸시까지만 자동화하고 이 단계는 의도적으로 수동으로 남김. 클러스터가 비용 때문에 상시 떠 있지 않아서, push마다 자동 `kubectl apply`를 걸면 클러스터 없을 때 실패하거나 다른 팀 작업 중에 재배포가 끼어들 위험이 있음. 클러스터를 상시 운영하기로 결정하면 재검토