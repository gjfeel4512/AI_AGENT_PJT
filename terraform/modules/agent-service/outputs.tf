output "ecr_repository_url" {
  value = aws_ecr_repository.agent.repository_url
}

output "role_arn" {
  description = "k8s ServiceAccount annotation (eks.amazonaws.com/role-arn)에 쓰는 IRSA 역할 ARN"
  value       = aws_iam_role.agent_service.arn
}

output "dart_api_key_secret_arn" {
  description = "apply 후 1회 aws secretsmanager put-secret-value로 실제 키를 넣어야 함"
  value       = aws_secretsmanager_secret.dart_api_key.arn
}
