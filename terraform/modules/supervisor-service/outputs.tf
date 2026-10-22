output "ecr_repository_url" {
  value = aws_ecr_repository.supervisor.repository_url
}

output "ecr_repository_arn" {
  description = "CI/CD(github-actions-oidc 모듈)가 ECR push 권한을 이 리소스로 좁히는 데 씀"
  value       = aws_ecr_repository.supervisor.arn
}

output "role_arn" {
  description = "k8s ServiceAccount annotation (eks.amazonaws.com/role-arn)에 쓰는 IRSA 역할 ARN"
  value       = aws_iam_role.supervisor_service.arn
}

output "kis_credentials_secret_arn" {
  description = "apply 후 1회 aws secretsmanager put-secret-value로 실제 KIS 키를 넣어야 함"
  value       = aws_secretsmanager_secret.kis_credentials.arn
}
