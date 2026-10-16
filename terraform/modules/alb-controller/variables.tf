variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "oidc_provider_arn" {
  description = "eks 모듈의 oidc_provider_arn - IRSA 트러스트 정책에 씀"
  type        = string
}

variable "oidc_provider_url" {
  description = "eks 모듈의 oidc_provider_url (https:// 제거된 형태)"
  type        = string
}

variable "allowed_cidrs" {
  description = "agent-api용 ALB에 접근 허용할 CIDR. EKS 퍼블릭 엔드포인트와 같은 팀 IP를 재사용 - 같은 네트워크 경계라 굳이 따로 안 둠."
  type        = list(string)
}
