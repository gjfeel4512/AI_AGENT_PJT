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

# 2026-07-15 이후 생성된 리포(이 리포도 포함, 2026-09-14 생성)는 GitHub Actions OIDC
# 토큰의 sub 클레임이 기본적으로 "repo:OWNER@OWNER_ID/REPO@REPO_ID:ref:..." 형식(변경 불가
# 식별자 포함)으로 바뀐다. 트러스트 정책이 이걸 모르고 옛 형식(OWNER/REPO만)으로 비교하면
# 영원히 AssumeRoleWithWebIdentity가 거부된다 - CD가 생성 이후 계속 실패하던 원인.
# `gh api repos/<owner>/<repo> --jq '{owner.id, id}'`로 조회해서 넣는다(소유자 변경/리포
# 이름 변경에도 안 바뀌는 값).
variable "github_owner_id" {
  description = "GitHub owner(계정)의 불변 숫자 ID. OIDC sub 클레임의 새 형식(@<ID>)에 필요."
  type        = string
}

variable "github_repo_id" {
  description = "GitHub 저장소의 불변 숫자 ID. OIDC sub 클레임의 새 형식(@<ID>)에 필요."
  type        = string
}

variable "ecr_repository_arns" {
  description = "이 역할이 push 가능한 ECR 리포지토리 ARN 목록 (agent/supervisor/report-agent 3개)"
  type        = list(string)
}
