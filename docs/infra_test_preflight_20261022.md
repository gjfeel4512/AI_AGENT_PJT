# 인프라 테스트 사전 점검 · 2026-10-22

## 확인한 사실

- 작업 기준과 원격 merge 모두 1e7cc85로 일치하며 새 원격 커밋은 없었다.
- 로컬 작업 변경은 아직 미커밋·미푸시 상태이다.
- 현재 AWS 계정은 827913617635, IAM 사용자는 de-ai-07이다.
- 프로젝트 클러스터는 us-west-1의 financeagent-dev-eks이며 ACTIVE, Kubernetes 1.35이다.
- 기존 기본 kubectl 컨텍스트는 별도 프로젝트 us-east-2의 steam-insight-dev였다. 기본값을 변경하지 않고 별도 kubeconfig를 생성했다.
- 올바른 프로젝트 클러스터에서도 현재 IAM 사용자로 Kubernetes 인증이 거부됐다. Deployment/Service/ServiceAccount 등의 실재 상태는 조회하지 못했다.
- 해당 클러스터의 인증 방식은 CONFIG_MAP이다. IAM 접근 항목 API로 등록 상태를 확인하는 방식은 사용할 수 없다.
- AWS ECR에 기존 agent 및 supervisor 저장소가 존재한다. report-reader DB 자격증명과 DART/KIS 시크릿도 이름·메타데이터만 확인했다. 비밀값은 출력하거나 수집하지 않았다.

## 준비한 수정

- sample/invest_agent_new/Dockerfile.dockerignore: Supervisor가 런타임에 읽는 agents/*.md 및 skills 문서가 루트의 *.md 제외 패턴 때문에 빠지지 않도록 전용 빌드 컨텍스트 규칙을 추가했다.
- 리포트 Docker 컨텍스트에서 테스트·로컬 QA 폴더를 추가 제외했다.
- k8s/report-integration-test.yaml: 기존 운영 이름·selector와 분리한 report-agent-test 및 supervisor-report-test Deployment/ClusterIP Service 초안. 새 Ingress/ALB를 생성하지 않는다.
- 예시 이미지는 placeholder이다. 빌드된 고유 태그/digest로 교체하고 서버 검증을 통과하기 전에는 적용하지 않는다.
- report-agent-test-runtime Secret은 반드시 읽기 전용 report_reader의 DB 연결과 필요한 API 키로 구성해야 한다. 기존 master/agent_app 비밀번호로 대체하지 않는다.
- 리포트 테스트의 Bedrock 생성은 비활성화했다. 단, Supervisor /ask의 분류·최종 답변은 별도 Bedrock 호출을 하므로 무료 검증 단계에서는 호출하지 않는다.

## 실제 변경하지 않은 것

원격 브랜치, 운영 Deployment/Service/Ingress, IAM/EKS 접근 설정, DB 스키마·데이터·비밀번호, 기존 이미지 latest 태그를 변경하지 않았다. 별도 kubeconfig와 로컬 파일만 준비했다. 외부 서비스 배포·유료 AI 호출은 아직 하지 않았다.

## 진행 순서

1. 현재 계정의 클러스터 접근 등록 또는 이미 승인된 프로젝트 계정으로 접속할 필요가 있다. CONFIG_MAP 인증을 임의로 변경하거나 관리자 권한을 추가하지 않는다.
2. Docker Linux 엔진 연결을 확인한 뒤 두 이미지를 빌드하고, 런타임 프롬프트·health·무료 경로를 컨테이너에서 검사한다.
3. 읽기 전용 DB Secret과 테스트용 리소스 명세를 확인한다. 기존 agent-api 서비스의 실제 포트(8000/8010)도 클러스터 조회 후 맞춘다.
4. 고유 이미지 태그로 업로드하고 서버 dry-run을 거쳐 테스트 자원만 배포한다.
5. port-forward로 health 및 리포트 입력 검증 → 템플릿 실제 자료 리포트를 검사한다.
6. 별도 유료 호출 범위를 정한 뒤 Supervisor 자연어 분류와 Bedrock 리포트 통합을 검증한다.
7. 테스트 자원만 정리하며 운영 서비스를 변경하지 않는다. emptyDir 기반 결과는 테스트 Pod 삭제 시 사라지므로 결과를 먼저 보관한다.


## 후속 점검 결과

사용자가 관리자에게 클러스터 접근 등록을 요청하기로 했다. 등록 완료 전까지 클러스터 자원을 생성·수정하지 않는다.

- Docker Linux 엔진 연결 완료.
- 리포트 이미지 빌드 성공: `financeagent-report:integration-20261022`.
- Supervisor 이미지 빌드 성공: `financeagent-supervisor:integration-20261022`.
- 리포트 이미지 ID: `sha256:1fd9c063cd80b47fa3b580b6560cecbd47f0e3bd1e339f2e6c92f6804b2f53ca`.
- Supervisor 이미지 ID: `sha256:f9b1ea85ab7d5e09e995bc223a030723c7fea1e282d589f4417cfc3e6e020324`.
- 네트워크 차단 컨테이너 검증: 리포트 health·유료 비활성화·입력 계약·자식 프로세스 mock 생성 통과.
- 네트워크 차단 Supervisor 검증: import·역할 프롬프트·skill 문서·리포트 UI·요청 ID·health 함수 통과. KIS lifespan 및 LLM은 실행하지 않음.
- 두 이미지 모두 pip check 통과, .env 파일 미포함 확인.
- 로컬 배포 명세 검사 통과: 테스트 전용 이름·selector 일치·ClusterIP 전용·유료 리포트 비활성화.
- Kubernetes 서버 dry-run과 실제 배포는 인증 거부로 미실행. ECR 업로드·운영 자원 변경·DB 조회·유료 AI 호출 없음.

현재 다음 단계: 관리자 등록 완료 → 올바른 kubeconfig로 접근 확인 → 실제 운영 서비스 포트·서비스계정 확인 → 테스트용 Secret 준비 → 고유 이미지 업로드 및 서버 dry-run → 분리 배포.
