# CI/CD용 GitHub Actions OIDC - 정적 AWS 액세스 키를 GitHub Secrets에 저장하는 대신,
# agent-service(IRSA)와 같은 철학으로 역할을 맡아 임시 자격증명만 발급받는다.
#
# 주의(공유 계정): token.actions.githubusercontent.com용 OIDC Provider는 AWS 계정에
# URL 하나당 하나만 존재할 수 있다(다른 팀 리포도 같은 URL을 쓰면 충돌). 2026-10-16 기준
# `aws iam list-open-id-connect-providers`로 확인했을 때 이 URL은 계정에 없었음 - 만약
# 나중에 "EntityAlreadyExists" 에러가 나면, 이 resource를
# data "aws_iam_openid_connect_provider"로 바꿔서 기존 것을 재사용할 것.
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
  thumbprint_list = [
    "6938fd4d98bab03faadb97b34396831e3780aea1",
    "1c58a3a8518e8759bf075b76b750d4f2df264fcd",
  ]
}

locals {
  name                = "${var.project_name}-${var.environment}"
  github_repo_parts   = split("/", var.github_repo) # ["owner", "repo"]
  github_repo_owner   = local.github_repo_parts[0]
  github_repo_name    = local.github_repo_parts[1]
}

# main 브랜치 push에서만 이 역할을 맡을 수 있다(다른 브랜치/PR/다른 리포는 거부됨).
resource "aws_iam_role" "github_actions" {
  name = "${local.name}-github-actions-ecr-push"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = aws_iam_openid_connect_provider.github.arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = { "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com" }
        # 2026-07-15 이후 생성된 리포는 sub 클레임에 불변 ID가 붙은 새 형식을 쓴다
        # (repo:OWNER/REPO:... 가 아니라 repo:OWNER@OWNER_ID/REPO@REPO_ID:...).
        StringLike = { "token.actions.githubusercontent.com:sub" = "repo:${local.github_repo_owner}@${var.github_owner_id}/${local.github_repo_name}@${var.github_repo_id}:ref:refs/heads/main" }
      }
    }]
  })
}

# ECR push만 가능 - EKS/RDS/Secrets Manager 등 다른 권한은 전혀 없음(최소권한).
resource "aws_iam_role_policy" "github_actions_ecr_push" {
  name = "${local.name}-github-actions-ecr-push-policy"
  role = aws_iam_role.github_actions.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "EcrAuth"
        Effect   = "Allow"
        Action   = ["ecr:GetAuthorizationToken"]
        Resource = "*" # 이 액션은 AWS 사양상 리소스 레벨 제한이 안 됨
      },
      {
        Sid    = "EcrPush"
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability",
          "ecr:BatchGetImage",
          "ecr:PutImage",
          "ecr:InitiateLayerUpload",
          "ecr:UploadLayerPart",
          "ecr:CompleteLayerUpload",
        ]
        Resource = var.ecr_repository_arns
      }
    ]
  })
}
