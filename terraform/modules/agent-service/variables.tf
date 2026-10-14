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
  description = "agent 서비스가 배포될 쿠버네티스 네임스페이스 (eks 모듈 fargate_namespaces에 포함돼 있어야 함)"
  type        = string
  default     = "agent"
}

variable "service_account_name" {
  type    = string
  default = "agent-service"
}

variable "vector_db_secret_arn" {
  description = "vector-db 모듈의 secret_arn - 이 역할에 읽기 권한 부여"
  type        = string
}

variable "bedrock_inference_profile_ids" {
  description = "이 역할이 invoke 가능한 Bedrock 크로스리전 추론 프로필 - 환경(envs/*)마다 다를 수 있어서 모듈 기본값은 Nova만 둔다. 2026-10-14: Claude가 Marketplace 권한으로 막혀있다던 2026-10-13 결론은 틀렸음을 이 역할로 직접 재검증함(agent-service 정책에 Claude ARN이 없었던 게 진짜 원인) - Claude를 쓰려면 envs/<env>에서 이 변수를 덮어쓸 것."
  type        = list(string)
  default     = ["us.amazon.nova-lite-v1:0", "us.amazon.nova-pro-v1:0"]
}

variable "bedrock_foundation_model_ids" {
  description = "크로스리전 추론 프로필 사용 시 실제 라우팅되는 리전들의 파운데이션 모델 ARN에도 InvokeModel 권한이 필요함"
  type        = list(string)
  default     = ["amazon.nova-lite-v1:0", "amazon.nova-pro-v1:0"]
}
