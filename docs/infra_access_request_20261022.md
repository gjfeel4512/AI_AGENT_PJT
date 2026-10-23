# 관리자에게 전달할 EKS 접근 등록 요청

리포트 Agent 통합 테스트를 위해 다음 IAM 사용자에 대한 기존 프로젝트 클러스터 접근 등록을 확인해 주세요.

- AWS 계정: 827913617635
- 리전: us-west-1
- EKS 클러스터: financeagent-dev-eks
- IAM 사용자: arn:aws:iam::827913617635:user/de-ai-07
- 대상 네임스페이스: agent
- 현재 상태: AWS STS/클러스터 정보 조회는 가능하지만 kubectl은 인증 거부. 클러스터 인증 방식은 CONFIG_MAP.

필요한 작업은 기존 리소스 상태 조회 및 별도 테스트 리소스(report-agent-test, supervisor-report-test)의 배포·로그·port-forward·정리입니다. 운영 Deployment/Ingress 변경이나 클러스터 전체 관리자 권한이 필요한 작업은 아닙니다. 기존 관리 정책에 맞춰 최소 범위로 등록해 주세요. 클러스터 인증 방식을 임의로 전환할 필요는 없습니다.

후속 배포에는 읽기 전용 report_reader DB 연결과 DART 키가 들어 있는 테스트용 Secret(report-agent-test-runtime)도 필요합니다. 비밀값은 채팅이나 문서에 붙이지 않고 기존 안전한 전달 경로로 관리합니다.

접근 등록이 완료되면 사용자 쪽에서 별도 kubeconfig로 접속 상태를 다시 확인하겠습니다.
