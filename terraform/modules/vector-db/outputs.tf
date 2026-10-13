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
  description = "RDS 마스터 계정 시크릿. DB 부트스트랩(롤 생성) 1회성 Job에서만 쓰고, agent-service에는 안 줌."
  value       = aws_secretsmanager_secret.db.arn
}

output "agent_app_secret_arn" {
  description = "agent-service IAM 정책이 실제로 읽는 최소권한 롤(agent_app) 시크릿"
  value       = aws_secretsmanager_secret.agent_app.arn
}
