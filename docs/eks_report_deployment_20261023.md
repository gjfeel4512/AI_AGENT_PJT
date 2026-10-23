# EKS 리포트 Agent 배포 결과 · 2026-10-23

## 현재 상태

리포트 전용 네임스페이스에 배포하고 실제 DB 읽기·공시/뉴스·Bedrock 생성까지 확인했다. **기존 공용 사이트의 Supervisor 연결은 아직 적용하지 않았다.** 현재 계정은 agent 네임스페이스 조회만 가능하므로 아래 관리자용 연결 패치가 필요하다.

- 클러스터: financeagent-dev-eks / us-west-1
- 네임스페이스: report-agent
- Deployment / Service: report-agent-api (ClusterIP,8000)
- 내부 주소: http://report-agent-api.report-agent.svc.cluster.local:8000
- ServiceAccount: report-service, 토큰 자동 마운트 안 함. 다른 팀 IRSA 역할 재사용 안 함.
- 리포트 이미지: financeagent-dev-report-agent@sha256:55f2ce01fa24df3f4925ff255f15a59b8ee692a1ec2649d33ab11db0a9e252f8
- 모델: us.anthropic.claude-sonnet-5 / us-east-1. 이번 검증은 Haiku5.5 검증이 아니다.
- 키: 사용자 명시 승인 후 report-agent/report-agent-runtime Secret에 주입. 본인 로컬 Bedrock/네이버 키 및 DART·report_reader DB 연결만 사용. 이미지·Git·로그에 비밀값 없음.
- 인프라 최신 origin/merge/all-branches=1481c9f 확인. 작업 기준 이후 변경은 네임스페이스·권한·ECR 인프라 파일이며 기존 Agent 기능 코드 변경은 없었다.

## 검증

- 리포트 전체:296 passed,2 skipped(로컬 DB 연결 테스트).
- Supervisor 전체:198 passed. 기존 시세·재무 회귀 포함.
- 인증 테스트의 기존 토큰 출력 기대를 비출력 검증으로 바꾸고 POSIX 권한 비트는 Windows와 구분했다. KIS 인증 구현은 수정하지 않았다.
- 혼합 요청의 실제 미연결 리포트는 기존 종합 경로를 유지하도록 보완했다. 성공한 리포트의 상태만 확정 publication으로 표시한다.
- 이미지 health/import/prompts/UI/no .env/pip check 통과.
- EKS DB 조회: current_user=report_reader,transaction_read_only=on,SELECT=true,INSERT/UPDATE/DELETE=false. agent_financial_cache의 삼성전자 캐시4건 확인. 실제 쓰기 쿼리로 시험하지 않았다.
- 실생성 run_id=b458ce90b81642e785259afc82b7f4ba: succeeded,168.0479초,리포트 유료호출4회. 5개년 매출·영업이익·순이익15개 값 모두 team-db 출처.
- 발행 상태는 limited/analysis이며 완전한 편집 승인을 받은 결과로 간주하지 않는다.
- Markdown/JSON 다운로드와 같은 request_id 재사용(reused=true) 확인.
- 최초 AI 시도 run_id=78ab3e564e3a48569262c07902adf745는 초안 필수 항목 누락(parameter name=summary)으로 invalid_report,유료1회 후실패했다. 내용을 추정해 복구하거나 자동 재시도하지 않았다. 원인 확인 후 새 요청1회로 위 성공을 확인했다. 간헐적 구조화 실패는 남아 있다.
- 기존 agent-api와 supervisor-api는 배포 전후1/1 Running,동일Pod,재시작0이다. 해당 Deployment/Service/Ingress/역할/latest태그는 변경하지 않았다.

## 기존 사이트 연결용 관리자 절차 (아직 미적용)

관리자에게 아래 파일3개를 전달한다.

1. k8s/report-agent-service.yaml: 실제 적용된 리포트 서비스 명세.
2. k8s/supervisor-report-connect.patch.json: 기존 Supervisor 이미지와 REPORT_AGENT_URL/WRITER만 추가·교체하는 JSON Patch.
3. k8s/supervisor-report-rollback.patch.json: 해당 연결만 되돌리는 패치.

후보 이미지는 **현재 운영 Supervisor의 정확한 이미지3b8107a2…를 기반으로 코드/UI만 얹었다. 설치된 의존성·진입점은 유지**했다. 파일:sample/invest_agent_new/Dockerfile.report-integration. 후보 digest는532300aa214d38289a9f88cebfb7f6a42a057e0bda4e8eb748b4efc5731b2538이며 전용 ECR에 업로드 완료했다. v1/v2후보가 아닌 이v3후보만 연결 파일이 참조한다.

```powershell
# 권한 있는 관리자 실행. 먼저 현재 상태와 기준 이미지/변경분을 검토한다.
kubectl patch deployment supervisor-api -n agent --type=json --patch-file=k8s/supervisor-report-connect.patch.json --dry-run=server
kubectl patch deployment supervisor-api -n agent --type=json --patch-file=k8s/supervisor-report-connect.patch.json
kubectl rollout status deployment/supervisor-api -n agent --timeout=180s
```

패치는 generation=4와 기존 이미지·환경변수 위치를 검사한다. 다른 사람이 배포한 뒤면 안전하게 실패하므로 검사를 지우고 강제로 적용하지 말고 최신 상태로 다시 검토한다. 기존 BEDROCK_REGION/MODEL_ID,KIS Secret 참조,FINANCE_TEAM_AGENT_URL,서비스계정·포트·리소스를 보존한다. 실제 현재 설정 사본에 대한 오프라인 연결/롤백 검증은 통과했으며 관리자 서버 dry-run은 아직 미실행이다.

적용 후 시세 단독,재무 단독,리포트 요청과 혼합 요청을 확인한다. 기존 공용 Ingress/ALB를 추가하거나 변경하지 않는다. 문제가 있으면 아래 최소 롤백을 사용한다. 롤백도 generation=5 검사로 이후 다른 배포를 덮지 않도록 했다.

```powershell
kubectl patch deployment supervisor-api -n agent --type=json --patch-file=k8s/supervisor-report-rollback.patch.json
kubectl rollout status deployment/supervisor-api -n agent --timeout=180s
```

## 운영상 남은 조건

- 현재 결과·중복 요청 기록과 수집 캐시는 emptyDir이다. 같은 Pod 안에서는 중복 방지가 검증됐지만 Pod교체 시 기록이 사라진다. 공용 사용 전 결과·중복 요청 기록의 영구 저장 정책을 정해야 한다.
- Bedrock은 본인 API키 Secret 방식이다. 키 갱신은 Secret교체와 리포트 Pod재시작이 필요하며, 전용 IRSA로 전환하려면 관리자 인프라 설정이 별도로 필요하다.
- Bedrock 구조화 응답의 간헐 실패를 없앴다고 보증하지 않는다. 실패 기록을 보존하며 무제한 자동 재시도는 하지 않는다.
- 리포트 전용 자원만 배포/수정했다. 기존 팀 서비스의 오류가 절대 발생하지 않는다는 보장은 아니며, 사이트 연결은 관리자의 최소 변경·검증·되돌리기 절차를 거친다.

로컬 확인 경로(이 컴퓨터의 port-forward 실행 중에만 유효): http://127.0.0.1:18040/?run=b458ce90b81642e785259afc82b7f4ba . 이것은 EKS리포트 Agent단독 화면이며 공용 Supervisor화면 연결 완료를 뜻하지 않는다.

원시 결과와 다운로드는 원본 작업 폴더 .qa_non_report_screen/infra_results/eks-live-* 파일에 로컬 보관했다. 커밋·푸시·통합 브랜치 merge는 하지 않았다.
