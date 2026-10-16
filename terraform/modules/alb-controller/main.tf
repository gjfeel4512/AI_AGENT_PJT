# EKS에 ALB(Application Load Balancer)를 붙이는 표준 방법은 AWS Load Balancer Controller를
# 클러스터에 설치하고, Ingress 리소스를 만들면 컨트롤러가 ALB를 자동으로 프로비저닝하는 것이다.
# 이 모듈은 그 컨트롤러가 필요로 하는 IAM(IRSA)만 만든다 - 컨트롤러 자체 설치(Helm)와
# agent-api용 Ingress 리소스는 k8s/ 매니페스트 쪽에서 다룬다.
#
# IAM 정책은 AWS가 공식 배포하는 문서를 그대로 받아서 쓴다(iam_policy.json, 2026-10-16
# kubernetes-sigs/aws-load-balancer-controller 리포에서 받음) - 직접 타이핑하면 권한이
# 빠지거나 넘칠 위험이 커서 공식 문서를 그대로 신뢰하는 쪽을 택함.

locals {
  name = "${var.project_name}-${var.environment}"
}

resource "aws_iam_policy" "alb_controller" {
  name   = "${local.name}-alb-controller-policy"
  policy = file("${path.module}/iam_policy.json")
}

resource "aws_iam_role" "alb_controller" {
  name = "${local.name}-alb-controller-irsa"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = var.oidc_provider_arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "${var.oidc_provider_url}:aud" = "sts.amazonaws.com"
          # kube-system 네임스페이스의 aws-load-balancer-controller ServiceAccount만 이 역할을 맡을 수 있음
          "${var.oidc_provider_url}:sub" = "system:serviceaccount:kube-system:aws-load-balancer-controller"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "alb_controller" {
  role       = aws_iam_role.alb_controller.name
  policy_arn = aws_iam_policy.alb_controller.arn
}

# agent-api용 ALB 전용 SG - EKS 퍼블릭 엔드포인트와 같은 팀 IP만 허용. ALB 자체가 인터넷에
#떠도, 이 SG가 없으면 누구나 접근해서 재무 Agent를 호출 -> DART/Bedrock 비용을 소모시킬 수 있음.
resource "aws_security_group" "agent_api_alb" {
  name        = "${local.name}-agent-api-alb-sg"
  description = "agent-api ALB ingress - restricted to team IP only" # GroupDescription: ASCII only
  vpc_id      = var.vpc_id

  ingress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = var.allowed_cidrs
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${local.name}-agent-api-alb-sg"
  }
}
