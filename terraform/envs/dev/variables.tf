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

variable "eks_public_access_cidrs" {
  description = <<-EOT
    EKS API 서버 퍼블릭 엔드포인트 접근 허용 CIDR. 기본값은 0.0.0.0/0(전체 인터넷) -
    2026-10-13 보안 리뷰에서 발견된 불필요하게 넓은 공격 표면. 팀원들의 실제 공인 IP를
    알게 되면 ["x.x.x.x/32", ...] 형태로 좁혀서 override할 것.
  EOT
  type        = list(string)
  default     = ["0.0.0.0/0"]
}
