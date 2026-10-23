module "network" {
  source = "../../modules/network"

  project_name = var.project_name
  environment  = var.environment

  # 아래 값들은 기본값을 그대로 쓰거나 필요에 맞게 조정.
  # vpc_cidr             = "10.20.0.0/16"
  # azs                  = ["ap-northeast-2a", "ap-northeast-2c"]
  # public_subnet_cidrs  = ["10.20.0.0/24", "10.20.1.0/24"]
  # private_subnet_cidrs = ["10.20.10.0/24", "10.20.11.0/24"]
  single_nat_gateway = true # dev는 비용 절약을 위해 NAT 1개만 사용
}

module "eks" {
  source = "../../modules/eks"

  project_name = var.project_name
  environment  = var.environment

  private_subnet_ids              = module.network.private_subnet_ids
  control_plane_security_group_id = module.network.eks_cluster_security_group_id
  kafka_security_group_id         = module.network.kafka_security_group_id
  vector_db_security_group_id     = module.network.vector_db_security_group_id

  # 2026-10-13 보안 리뷰: 기본값(0.0.0.0/0)은 전체 인터넷에 열려있다는 뜻.
  # 팀원 공인 IP를 알면 여기에 ["x.x.x.x/32", ...] 형태로 좁혀서 override할 것.
  public_access_cidrs = var.eks_public_access_cidrs
}

module "vector_db" {
  source = "../../modules/vector-db"

  project_name = var.project_name
  environment  = var.environment

  private_subnet_ids          = module.network.private_subnet_ids
  vector_db_security_group_id = module.network.vector_db_security_group_id
}

module "agent_service" {
  source = "../../modules/agent-service"

  project_name = var.project_name
  environment  = var.environment
  aws_region   = var.aws_region

  oidc_provider_arn    = module.eks.oidc_provider_arn
  oidc_provider_url    = module.eks.oidc_provider_url
  vector_db_secret_arn = module.vector_db.agent_app_secret_arn # 최소권한 롤 전용 시크릿 (마스터 계정 아님)

  # Claude로 전환(2026-10-14) - agent-service 역할로 직접 invoke 테스트해서 정상 동작 확인함.
  # Nova ARN도 같이 둬서 LLM_PROVIDER/BEDROCK_MODEL_ID만 바꾸면 언제든 되돌릴 수 있게 함.
  # Haiku 4.5 -> 5.5로 올림(2026-10-22).
  bedrock_inference_profile_ids = [
    "us.amazon.nova-lite-v1:0", "us.amazon.nova-pro-v1:0", "us.anthropic.claude-haiku-5-5",
  ]
  bedrock_foundation_model_ids = [
    "amazon.nova-lite-v1:0", "amazon.nova-pro-v1:0", "anthropic.claude-haiku-5-5",
  ]
}

module "supervisor_service" {
  source = "../../modules/supervisor-service"

  project_name = var.project_name
  environment  = var.environment
  aws_region   = var.aws_region

  oidc_provider_arn = module.eks.oidc_provider_arn
  oidc_provider_url = module.eks.oidc_provider_url

  # agent_service와 동일 모델 세트 - Supervisor도 Bedrock Claude Haiku 5.5를 씀.
  bedrock_inference_profile_ids = [
    "us.amazon.nova-lite-v1:0", "us.amazon.nova-pro-v1:0", "us.anthropic.claude-haiku-5-5",
  ]
  bedrock_foundation_model_ids = [
    "amazon.nova-lite-v1:0", "amazon.nova-pro-v1:0", "anthropic.claude-haiku-5-5",
  ]
}

module "cicd" {
  source = "../../modules/cicd"

  project_name = var.project_name
  environment  = var.environment

  github_repo      = var.github_repo
  github_owner_id  = var.github_owner_id
  github_repo_id   = var.github_repo_id
  ecr_repository_arns = [
    module.agent_service.ecr_repository_arn,
    module.supervisor_service.ecr_repository_arn,
    aws_ecr_repository.report_agent.arn,
  ]
}

# 세호님(보고서 Agent, agents/ai_report_agent/finance_agent/) 전용 ECR - 본인 이미지가
# 없어서 report-agent 네임스페이스의 테스트 배포가 우리 agent 이미지로 떠있던 문제(2026-10-22)
# 발견 후 추가. 공유 계정 정책(DE-AI-Resource-Isolation-Policy)이 ECR을 서비스 단위로
# 넓게 허용해서 de-ai-07이 이미 push 가능 - IRSA 역할은 따로 안 만듦(본인이 FINANCE_TEAM_
# DATABASE_URL을 k8s Secret으로 직접 주입하는 방식이라 Secrets Manager+IRSA가 필요 없음).
resource "aws_ecr_repository" "report_agent" {
  name                 = "${var.project_name}-${var.environment}-report-agent"
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}

module "alb_controller" {
  source = "../../modules/alb-controller"

  project_name = var.project_name
  environment  = var.environment

  vpc_id            = module.network.vpc_id
  oidc_provider_arn = module.eks.oidc_provider_arn
  oidc_provider_url = module.eks.oidc_provider_url
  allowed_cidrs     = var.eks_public_access_cidrs # 같은 팀 네트워크 경계 재사용
}

# ALB -> agent-api 파드 인바운드 허용. Fargate 파드는 EKS가 자동 생성하는
# cluster_security_group_id에 속하는데(eks 모듈 참고), agent-api ALB는 alb_controller
# 모듈의 전용 SG를 쓰므로 그 둘을 여기(root)에서 연결한다 - eks/alb_controller 모듈끼리
# 서로 참조하게 하면 순환 의존성이 생겨서 root에 둠. 2026-10-16: 이게 없어서 ALB 헬스체크가
# Target.Timeout으로 계속 실패했었음.
resource "aws_security_group_rule" "agent_api_from_alb" {
  type                     = "ingress"
  description              = "agent-api access from its ALB"
  from_port                = 8000
  to_port                  = 8000
  protocol                 = "tcp"
  security_group_id        = module.eks.cluster_security_group_id
  source_security_group_id = module.alb_controller.security_group_id
}

# Supervisor도 agent-api와 같은 ALB 보안그룹을 재사용(같은 팀 IP 제한, 별도 Ingress/ALB) -
# 포트만 다르게 별도 규칙으로 연다.
resource "aws_security_group_rule" "supervisor_api_from_alb" {
  type                     = "ingress"
  description              = "supervisor-api access from its ALB"
  from_port                = 8020
  to_port                  = 8020
  protocol                 = "tcp"
  security_group_id        = module.eks.cluster_security_group_id
  source_security_group_id = module.alb_controller.security_group_id
}

# Kafka(MSK)/Airflow는 당분간 로컬 docker-compose에 남겨두기로 결정 (2026-10-13).
# 추후 MWAA/MSK로 옮길 때 이 파일에 모듈을 추가.
