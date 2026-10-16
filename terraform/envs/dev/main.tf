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
  bedrock_inference_profile_ids = [
    "us.amazon.nova-lite-v1:0", "us.amazon.nova-pro-v1:0", "us.anthropic.claude-haiku-4-5-20251001-v1:0",
  ]
  bedrock_foundation_model_ids = [
    "amazon.nova-lite-v1:0", "amazon.nova-pro-v1:0", "anthropic.claude-haiku-4-5-20251001-v1:0",
  ]
}

module "cicd" {
  source = "../../modules/cicd"

  project_name = var.project_name
  environment  = var.environment

  github_repo        = var.github_repo
  ecr_repository_arn = module.agent_service.ecr_repository_arn
}

# Kafka(MSK)/Airflow는 당분간 로컬 docker-compose에 남겨두기로 결정 (2026-10-13).
# 추후 MWAA/MSK로 옮길 때 이 파일에 모듈을 추가.
