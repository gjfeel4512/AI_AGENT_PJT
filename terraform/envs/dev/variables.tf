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

variable "github_repo" {
  description = "CI/CD(GitHub Actions OIDC)가 ECR push 역할을 맡을 수 있는 owner/repo. main 브랜치 push에서만 허용됨(modules/cicd 참고)."
  type        = string
  default     = "gjfeel4512/AI_AGENT_PJT"
}

# 이 리포(2026-09-14 생성, GitHub의 2026-07-15 기준일 이후)는 OIDC sub 클레임에
# 불변 ID가 붙는 새 형식을 쓴다 - modules/cicd 주석 참고. `gh api repos/gjfeel4512/AI_AGENT_PJT
# --jq '{owner: .owner.id, repo: .id}'`로 조회한 값. 리포 이름/소유자 변경에도 안 바뀜.
variable "github_owner_id" {
  description = "gjfeel4512 계정의 불변 GitHub 숫자 ID"
  type        = string
  default     = "307806054"
}

variable "github_repo_id" {
  description = "AI_AGENT_PJT 저장소의 불변 GitHub 숫자 ID"
  type        = string
  default     = "1369574252"
}

variable "eks_public_access_cidrs" {
  description = <<-EOT
    EKS API 서버 퍼블릭 엔드포인트 접근 허용 CIDR. 2026-10-13 보안 리뷰에서 발견된
    불필요하게 넓은 공격 표면(기본값 0.0.0.0/0)을 2026-10-16에 좁힘 - 팀이 같은
    와이파이 뒤(NAT)에 있어서 전부 공인 IP 하나(curl ifconfig.me로 확인)로 보임.
    주의: 이 와이파이를 벗어나면(집/카페/테더링) 다른 IP라 접근이 막힌다 - 그럴 땐
    그 시점의 공인 IP를 이 목록에 추가로 넣을 것. 공유기 재시작 등으로 IP가 바뀌면
    이 값도 다시 확인해서 갱신해야 함(고정 IP 아님).
  EOT
  type        = list(string)
  default     = ["222.108.125.33/32"]
}
