output "db_endpoint" {
  value = aws_db_instance.this.address
}

output "db_port" {
  value = aws_db_instance.this.port
}

output "db_name" {
  value = var.db_name
}

output "secret_arn" {
  description = "agent-service IAM 정책에서 secretsmanager:GetSecretValue 허용 대상으로 쓰임"
  value       = aws_secretsmanager_secret.db.arn
}
