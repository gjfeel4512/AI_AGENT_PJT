variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "private_subnet_ids" {
  description = "DB 서브넷 그룹에 쓸 프라이빗 서브넷 ID 목록 (2개 이상 AZ 필요)"
  type        = list(string)
}

variable "vector_db_security_group_id" {
  description = "network 모듈의 vector_db_security_group_id"
  type        = string
}

variable "db_name" {
  type    = string
  default = "agent_financial"
}

variable "master_username" {
  type    = string
  default = "dartline_admin"
}

variable "instance_class" {
  description = "dev/수업 시연용 최소 사양 - 운영 전환 시 상향 검토"
  type        = string
  default     = "db.t4g.micro"
}

variable "allocated_storage" {
  type    = number
  default = 20
}

variable "engine_version" {
  description = "pgvector 확장을 지원하는 PostgreSQL 버전 (16.1 이상)"
  type        = string
  default     = "16.9"
}
