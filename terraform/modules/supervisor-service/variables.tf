variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "aws_region" {
  type = string
}

variable "oidc_provider_arn" {
  description = "eks 모듈의 oidc_provider_arn"
  type        = string
}

variable "oidc_provider_url" {
  description = "eks 모듈의 oidc_provider_url (https:// 제거된 형태)"
  type        = string
}

variable "namespace" {
  description = "Supervisor가 배포될 쿠버네티스 네임스페이스 (eks 모듈 fargate_namespaces에 포함돼 있어야 함) - agent-api와 같은 네임스페이스 재사용"
  type        = string
  default     = "agent"
}

variable "service_account_name" {
  type    = string
  default = "supervisor-service"
}

variable "bedrock_inference_profile_ids" {
  description = "이 역할이 invoke 가능한 Bedrock 크로스리전 추론 프로필 - agent-service와 동일 모델 세트"
  type        = list(string)
  default     = ["us.amazon.nova-lite-v1:0", "us.amazon.nova-pro-v1:0"]
}

variable "bedrock_foundation_model_ids" {
  description = "크로스리전 추론 프로필 사용 시 실제 라우팅되는 리전들의 파운데이션 모델 ARN에도 InvokeModel 권한이 필요함"
  type        = list(string)
  default     = ["amazon.nova-lite-v1:0", "amazon.nova-pro-v1:0"]
}
