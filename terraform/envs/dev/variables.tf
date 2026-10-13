variable "aws_region" {
  description = "AWS 리전"
  type        = string
  default     = "us-west-1"
}

variable "project_name" {
  description = "리소스 이름 프리픽스 (팀 프로젝트 이름 확정되면 변경, 예: dartline)"
  type        = string
  default     = "financeagent"
}

variable "environment" {
  description = "배포 환경"
  type        = string
  default     = "dev"
}
