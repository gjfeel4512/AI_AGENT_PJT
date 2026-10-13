# agent-service 모듈: 재무 Agent 컨테이너용 ECR 저장소 + IRSA 역할
#
# Claude(Anthropic)는 이 계정 공유 IAM 정책에 aws-marketplace:* 권한이 없어 Bedrock에서
# 막혀있다 (AccessDeniedException, 2026-10-13 확인). 그래서 1st-party라 Marketplace 구독이
# 필요 없는 Amazon Nova Lite/Pro로 전환하기로 결정함.

data "aws_caller_identity" "current" {}

locals {
  name = "${var.project_name}-${var.environment}"
}

resource "aws_secretsmanager_secret" "dart_api_key" {
  name = "${local.name}-dart-api-key"
}

# 값은 Terraform에 안 넣는다(실제 키가 git/state에 남지 않게). apply 후 1회:
#   aws secretsmanager put-secret-value --secret-id ${local.name}-dart-api-key --secret-string '{"DART_API_KEY":"..."}'

resource "aws_ecr_repository" "agent" {
  name                 = "${local.name}-agent"
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = {
    Name = "${local.name}-agent"
  }
}

resource "aws_iam_role" "agent_service" {
  name = "${local.name}-agent-service-irsa"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = var.oidc_provider_arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "${var.oidc_provider_url}:aud" = "sts.amazonaws.com"
          "${var.oidc_provider_url}:sub" = "system:serviceaccount:${var.namespace}:${var.service_account_name}"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "agent_service" {
  name = "${local.name}-agent-service-policy"
  role = aws_iam_role.agent_service.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "BedrockInvokeNova"
        Effect = "Allow"
        Action = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
        Resource = concat(
          [for id in var.bedrock_inference_profile_ids : "arn:aws:bedrock:${var.aws_region}:${data.aws_caller_identity.current.account_id}:inference-profile/${id}"],
          [for id in var.bedrock_foundation_model_ids : "arn:aws:bedrock:*::foundation-model/${id}"]
        )
      },
      {
        Sid      = "SecretsRead"
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = [var.vector_db_secret_arn, aws_secretsmanager_secret.dart_api_key.arn]
      }
    ]
  })
}
