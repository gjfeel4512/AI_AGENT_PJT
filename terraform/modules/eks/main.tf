# EKS 모듈 (Fargate-only, 노드그룹 없음)
#
# 주의: EKS Fargate 파드는 vpc_config.security_group_ids로 넘긴 커스텀 SG에
# 속하지 않는다. 컨트롤플레인 ENI에만 붙고, 파드 ENI는 EKS가 클러스터 생성 시
# 자동으로 만드는 cluster_security_group_id에 속한다. 그래서 Kafka/벡터DB 인바운드는
# 그 자동 생성 SG를 소스로 별도 aws_security_group_rule로 열어준다.

terraform {
  required_providers {
    tls = {
      source = "hashicorp/tls"
    }
  }
}

locals {
  name = "${var.project_name}-${var.environment}"
}

resource "aws_iam_role" "cluster" {
  name = "${local.name}-eks-cluster-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "eks.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "cluster" {
  role       = aws_iam_role.cluster.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy"
}

resource "aws_eks_cluster" "this" {
  name     = "${local.name}-eks"
  role_arn = aws_iam_role.cluster.arn
  version  = var.kubernetes_version

  vpc_config {
    subnet_ids              = var.private_subnet_ids
    security_group_ids      = [var.control_plane_security_group_id]
    endpoint_private_access = true
    endpoint_public_access  = true # 수업/팀 테스트용 - kubectl 접근 편의, 운영 전환 시 false 검토
    public_access_cidrs     = var.public_access_cidrs
  }

  depends_on = [aws_iam_role_policy_attachment.cluster]
}

# --- IRSA용 OIDC 공급자 ---

data "tls_certificate" "cluster" {
  url = aws_eks_cluster.this.identity[0].oidc[0].issuer
}

resource "aws_iam_openid_connect_provider" "this" {
  url             = aws_eks_cluster.this.identity[0].oidc[0].issuer
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = [data.tls_certificate.cluster.certificates[0].sha1_fingerprint]
}

# --- Fargate ---

resource "aws_iam_role" "fargate_pod_execution" {
  name = "${local.name}-eks-fargate-pod-execution-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "eks-fargate-pods.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "fargate_pod_execution" {
  role       = aws_iam_role.fargate_pod_execution.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSFargatePodExecutionRolePolicy"
}

# Fargate 로깅(aws-logging ConfigMap)은 Fluent Bit 사이드카를 이 role로 띄운다 -
# 로그를 CloudWatch에 쓰려면 이 role에 CloudWatch Logs 권한이 있어야 한다.
# (없으면 kubectl logs로 Job 끝나기 전에만 볼 수 있고, Job 지우면 로그도 같이 사라짐 - 2026-10-13)
resource "aws_iam_role_policy" "fargate_logging" {
  name = "${local.name}-eks-fargate-logging-policy"
  role = aws_iam_role.fargate_pod_execution.name

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "logs:CreateLogGroup",
        "logs:CreateLogStream",
        "logs:PutLogEvents",
        "logs:DescribeLogStreams",
        "logs:PutRetentionPolicy",
      ]
      Resource = "arn:aws:logs:*:*:log-group:/${var.project_name}-${var.environment}/fargate*"
    }]
  })
}

resource "aws_eks_fargate_profile" "default" {
  cluster_name           = aws_eks_cluster.this.name
  fargate_profile_name   = "${local.name}-default"
  pod_execution_role_arn = aws_iam_role.fargate_pod_execution.arn
  subnet_ids             = var.private_subnet_ids

  dynamic "selector" {
    for_each = var.fargate_namespaces
    content {
      namespace = selector.value
    }
  }
}

# CoreDNS는 kube-system 네임스페이스에 떠야 하는데, Fargate 클러스터는 이 네임스페이스를
# 매칭하는 프로필이 없으면 그 파드들이 영원히 Pending이다(스케줄할 데가 없음) -> 클러스터 안
# DNS 자체가 안 됨. selector는 ForceNew라 기존 default 프로필에 끼워넣는 대신 분리해서 추가.
resource "aws_eks_fargate_profile" "kube_system" {
  cluster_name           = aws_eks_cluster.this.name
  fargate_profile_name   = "${local.name}-kube-system"
  pod_execution_role_arn = aws_iam_role.fargate_pod_execution.arn
  subnet_ids             = var.private_subnet_ids

  selector {
    namespace = "kube-system"
  }
}

# 2026-10-22 보안 리뷰: agent 네임스페이스에 세호님(보고서 Agent, de-ai-07) 접근을 같이
# 두면, 그 네임스페이스에 이미 있는 agent-service/supervisor-service ServiceAccount(IRSA)를
# 자기 파드의 serviceAccountName으로 지정해서 Bedrock/Secrets Manager 권한을 빌려 쓸 수
# 있는 권한 상승 경로가 생긴다 - 신뢰 수준이 다른 워크로드라 네임스페이스를 분리한다.
# default 프로필의 selector 목록에 끼워넣으면 전체 교체(기존 agent-api/supervisor-api
# 파드 스케줄 중단 위험)가 나서, kube_system과 같은 패턴으로 별도 프로필을 둔다.
resource "aws_eks_fargate_profile" "report_agent" {
  cluster_name           = aws_eks_cluster.this.name
  fargate_profile_name   = "${local.name}-report-agent"
  pod_execution_role_arn = aws_iam_role.fargate_pod_execution.arn
  subnet_ids             = var.private_subnet_ids

  selector {
    namespace = "report-agent"
  }
}

# --- Fargate 파드가 실제로 속하는 EKS 생성 SG에서 Kafka/벡터DB 인바운드 허용 ---

resource "aws_security_group_rule" "kafka_from_eks_pods" {
  type                     = "ingress"
  description              = "Kafka access from EKS Fargate pods (Airflow/Agent)"
  from_port                = 9092
  to_port                  = 9098
  protocol                 = "tcp"
  security_group_id        = var.kafka_security_group_id
  source_security_group_id = aws_eks_cluster.this.vpc_config[0].cluster_security_group_id
}

resource "aws_security_group_rule" "vector_db_from_eks_pods" {
  type                     = "ingress"
  description              = "Vector DB (RDS Postgres) access from EKS Fargate pods (Agent service)"
  from_port                = 5432
  to_port                  = 5432
  protocol                 = "tcp"
  security_group_id        = var.vector_db_security_group_id
  source_security_group_id = aws_eks_cluster.this.vpc_config[0].cluster_security_group_id
}
