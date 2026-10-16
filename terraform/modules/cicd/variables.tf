variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "github_repo" {
  description = "owner/repo 형식 (예: gjfeel4512/AI_AGENT_PJT). 이 저장소의 main 브랜치 push에서만 역할을 쓸 수 있게 트러스트 정책에 박아넣는다."
  type        = string
}

variable "ecr_repository_arn" {
  description = "이 역할이 push 가능한 ECR 리포지토리 ARN (agent-service 모듈 출력)"
  type        = string
}
