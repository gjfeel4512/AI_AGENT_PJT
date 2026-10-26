# supervisor-service 모듈: Supervisor(태원님 담당, sample/invest_agent_new) 컨테이너용
# ECR 저장소 + IRSA 역할. agent-service 모듈과 같은 패턴(최소권한, Secrets Manager+IRSA)을
# 그대로 따른다 - 서비스는 독립이지만(옵션 C) 인프라 패턴은 통일.

data "aws_caller_identity" "current" {}

locals {
  name = "${var.project_name}-${var.environment}"
}

resource "aws_secretsmanager_secret" "kis_credentials" {
  name = "${local.name}-kis-credentials"
}

# 값은 Terraform에 안 넣는다(실제 키가 git/state에 남지 않게). apply 후 1회:
#   aws secretsmanager put-secret-value --secret-id ${local.name}-kis-credentials \
#     --secret-string '{"APP_KEY_REAL":"...","APP_SECRET_REAL":"..."}'

resource "aws_ecr_repository" "supervisor" {
  name                 = "${local.name}-supervisor"
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = {
    Name = "${local.name}-supervisor"
  }
}

resource "aws_iam_role" "supervisor_service" {
  name = "${local.name}-supervisor-service-irsa"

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

resource "aws_iam_role_policy" "supervisor_service" {
  name = "${local.name}-supervisor-service-policy"
  role = aws_iam_role.supervisor_service.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "BedrockInvoke"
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
        Resource = [aws_secretsmanager_secret.kis_credentials.arn]
      }
    ]
  })
}
