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

output "report_reader_secret_arn" {
  description = "보고서 Agent(세호님)가 agent_financial_cache를 읽기 전용으로 조회할 때 쓰는 롤(report_reader) 시크릿. 마스터/agent_app과 달리 EKS IAM 정책에 안 걸어뒀음 - 세호님 서비스가 아직 우리 EKS에 배포되지 않아서, bootstrap 때처럼 aws secretsmanager get-secret-value로 값만 꺼내 전달한다."
  value       = aws_secretsmanager_secret.report_reader.arn
}
