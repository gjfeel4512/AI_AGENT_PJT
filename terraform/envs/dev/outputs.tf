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
  value = module.vector_db.secret_arn
}

output "agent_ecr_repository_url" {
  value = module.agent_service.ecr_repository_url
}

output "agent_service_role_arn" {
  value = module.agent_service.role_arn
}
