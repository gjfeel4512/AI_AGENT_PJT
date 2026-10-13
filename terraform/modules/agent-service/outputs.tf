output "ecr_repository_url" {
  value = aws_ecr_repository.agent.repository_url
}

output "role_arn" {
  description = "k8s ServiceAccount annotation (eks.amazonaws.com/role-arn)에 쓰는 IRSA 역할 ARN"
  value       = aws_iam_role.agent_service.arn
}
