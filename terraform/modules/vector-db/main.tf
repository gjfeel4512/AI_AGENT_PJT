# 벡터DB 모듈: RDS PostgreSQL + pgvector (OpenSearch는 안 씀)
#
# pgvector 확장(CREATE EXTENSION vector;)은 DB 생성 후 접속해서 한 번 실행해야 한다.
# Terraform이 아니라 agent 쪽 마이그레이션/초기화 스크립트에서 처리.

terraform {
  required_providers {
    random = {
      source = "hashicorp/random"
    }
  }
}

locals {
  name = "${var.project_name}-${var.environment}"
}

resource "random_password" "db" {
  length  = 20
  special = false # 커넥션 스트링/Secrets Manager JSON에서 이스케이프 이슈 피하려고 특수문자 제외
}

# agent_app: agent-service가 실제로 쓰는 최소권한 롤의 비밀번호.
# 롤 자체(CREATE ROLE/GRANT)는 DB 접속이 필요해서 여기서 안 만들고, EKS 안에서 돌리는
# 1회성 psql Job이 이 값으로 생성한다 (보안 리뷰: agent-service가 마스터 계정을 그대로 쓰던 문제 수정).
resource "random_password" "agent_app" {
  length  = 20
  special = false
}

# report_reader: 세호님 보고서 Agent가 agent_financial_cache를 읽기 전용(Method B)으로
# 조회할 때 쓰는 최소권한 롤. agent_app(읽기+쓰기)을 그대로 공유하지 않고 SELECT만 주는
# 별도 계정 - 이 값도 agent_app과 동일하게 EKS 안의 1회성 psql Job이 롤을 생성한다.
resource "random_password" "report_reader" {
  length  = 20
  special = false
}

resource "aws_db_subnet_group" "this" {
  name       = "${local.name}-vector-db-subnet-group"
  subnet_ids = var.private_subnet_ids

  tags = {
    Name = "${local.name}-vector-db-subnet-group"
  }
}

resource "aws_db_instance" "this" {
  identifier     = "${local.name}-vector-db"
  engine         = "postgres"
  engine_version = var.engine_version
  instance_class = var.instance_class

  allocated_storage = var.allocated_storage
  storage_encrypted = true

  db_name  = var.db_name
  username = var.master_username
  password = random_password.db.result

  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [var.vector_db_security_group_id]
  publicly_accessible    = false

  backup_retention_period = 0    # dev: 비용 절약. 운영 전환 시 늘릴 것
  skip_final_snapshot     = true # dev: 삭제 시 스냅샷 생략
  deletion_protection     = false
  apply_immediately       = true

  tags = {
    Name = "${local.name}-vector-db"
  }
}

resource "aws_secretsmanager_secret" "db" {
  name = "${local.name}-vector-db-credentials"
}

resource "aws_secretsmanager_secret_version" "db" {
  secret_id = aws_secretsmanager_secret.db.id
  secret_string = jsonencode({
    username = var.master_username
    password = random_password.db.result
    host     = aws_db_instance.this.address
    port     = aws_db_instance.this.port
    dbname   = var.db_name
  })
}

resource "aws_secretsmanager_secret" "agent_app" {
  name = "${local.name}-vector-db-agent-app-credentials"
}

resource "aws_secretsmanager_secret_version" "agent_app" {
  secret_id = aws_secretsmanager_secret.agent_app.id
  secret_string = jsonencode({
    username = "agent_app"
    password = random_password.agent_app.result
    host     = aws_db_instance.this.address
    port     = aws_db_instance.this.port
    dbname   = var.db_name
  })
}

resource "aws_secretsmanager_secret" "report_reader" {
  name = "${local.name}-vector-db-report-reader-credentials"
}

resource "aws_secretsmanager_secret_version" "report_reader" {
  secret_id = aws_secretsmanager_secret.report_reader.id
  secret_string = jsonencode({
    username = "report_reader"
    password = random_password.report_reader.result
    host     = aws_db_instance.this.address
    port     = aws_db_instance.this.port
    dbname   = var.db_name
  })
}
