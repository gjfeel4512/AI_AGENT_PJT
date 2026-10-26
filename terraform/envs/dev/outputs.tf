output "vpc_id" {
  value = module.network.vpc_id
}

output "private_subnet_ids" {
  value = module.network.private_subnet_ids
}

output "public_subnet_ids" {
  value = module.network.public_subnet_ids
}

output "eks_cluster_name" {
  value = module.eks.cluster_name
}

output "eks_cluster_endpoint" {
  value = module.eks.cluster_endpoint
}

output "eks_oidc_provider_arn" {
  value = module.eks.oidc_provider_arn
}

output "vector_db_endpoint" {
  value = module.vector_db.db_endpoint
}

output "vector_db_secret_arn" {
  description = "RDS 마스터 계정 시크릿 (DB 부트스트랩 1회성 Job에서만 사용)"
  value       = module.vector_db.secret_arn
}

output "vector_db_agent_app_secret_arn" {
  description = "agent-service가 실제로 쓰는 최소권한 롤(agent_app) 시크릿"
  value       = module.vector_db.agent_app_secret_arn
}

output "agent_ecr_repository_url" {
  value = module.agent_service.ecr_repository_url
}

output "agent_service_role_arn" {
  value = module.agent_service.role_arn
}

output "dart_api_key_secret_arn" {
  value = module.agent_service.dart_api_key_secret_arn
}

output "supervisor_ecr_repository_url" {
  value = module.supervisor_service.ecr_repository_url
}

output "supervisor_service_role_arn" {
  value = module.supervisor_service.role_arn
}

output "kis_credentials_secret_arn" {
  value = module.supervisor_service.kis_credentials_secret_arn
}

output "github_actions_role_arn" {
  description = "GitHub Actions 워크플로우(.github/workflows/cd.yml)의 role-to-assume에 넣을 값"
  value       = module.cicd.github_actions_role_arn
}

output "alb_controller_role_arn" {
  description = "k8s ServiceAccount(aws-load-balancer-controller)의 eks.amazonaws.com/role-arn annotation에 쓸 값"
  value       = module.alb_controller.role_arn
}

output "agent_api_alb_security_group_id" {
  description = "agent-api Ingress 매니페스트의 alb.ingress.kubernetes.io/security-groups에 쓸 값"
  value       = module.alb_controller.security_group_id
}
