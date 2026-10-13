# DartLine 네트워크 모듈
# VPC, 퍼블릭/프라이빗 서브넷, NAT Gateway, 기본 보안그룹을 구성한다.
# EKS, MSK(Kafka), RDS/OpenSearch(vector DB), Airflow가 모두 이 VPC의 프라이빗 서브넷에 위치한다.

locals {
  name = "${var.project_name}-${var.environment}"
}

resource "aws_vpc" "this" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "${local.name}-vpc"
  }
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id

  tags = {
    Name = "${local.name}-igw"
  }
}

# --- 퍼블릭 서브넷 (NAT Gateway, ALB 등이 위치) ---

resource "aws_subnet" "public" {
  count                   = length(var.public_subnet_cidrs)
  vpc_id                  = aws_vpc.this.id
  cidr_block              = var.public_subnet_cidrs[count.index]
  availability_zone       = var.azs[count.index]
  map_public_ip_on_launch = true

  tags = {
    Name                     = "${local.name}-public-${var.azs[count.index]}"
    "kubernetes.io/role/elb" = "1"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.this.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.this.id
  }

  tags = {
    Name = "${local.name}-public-rt"
  }
}

resource "aws_route_table_association" "public" {
  count          = length(aws_subnet.public)
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# --- 프라이빗 서브넷 (EKS 노드, MSK, RDS/OpenSearch, Airflow가 위치) ---

resource "aws_subnet" "private" {
  count             = length(var.private_subnet_cidrs)
  vpc_id            = aws_vpc.this.id
  cidr_block        = var.private_subnet_cidrs[count.index]
  availability_zone = var.azs[count.index]

  tags = {
    Name                              = "${local.name}-private-${var.azs[count.index]}"
    "kubernetes.io/role/internal-elb" = "1"
  }
}

# --- NAT Gateway: 프라이빗 서브넷이 아웃바운드 인터넷(예: DART API 호출)을 쓸 수 있게 함 ---

resource "aws_eip" "nat" {
  count  = var.single_nat_gateway ? 1 : length(var.azs)
  domain = "vpc"

  tags = {
    Name = "${local.name}-nat-eip-${count.index}"
  }
}

resource "aws_nat_gateway" "this" {
  count         = var.single_nat_gateway ? 1 : length(var.azs)
  allocation_id = aws_eip.nat[count.index].id
  subnet_id     = aws_subnet.public[count.index].id

  tags = {
    Name = "${local.name}-nat-${count.index}"
  }

  depends_on = [aws_internet_gateway.this]
}

resource "aws_route_table" "private" {
  count  = var.single_nat_gateway ? 1 : length(var.azs)
  vpc_id = aws_vpc.this.id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.this[count.index].id
  }

  tags = {
    Name = "${local.name}-private-rt-${count.index}"
  }
}

resource "aws_route_table_association" "private" {
  count = length(aws_subnet.private)
  subnet_id = aws_subnet.private[count.index].id
  route_table_id = var.single_nat_gateway ? aws_route_table.private[0].id : aws_route_table.private[count.index].id
}

# --- 기본 보안그룹: 서비스별로 나중에 세부 규칙을 이 그룹들에 추가해나간다 ---

resource "aws_security_group" "eks_cluster" {
  name        = "${local.name}-eks-cluster-sg"
  # 주의: Fargate 파드는 이 SG가 아니라 EKS가 자동 생성하는 cluster_security_group_id에
  # 속한다(파드 트래픽 허용은 eks 모듈에서 그 SG를 소스로 별도 처리). 이 SG는 컨트롤플레인 ENI 전용.
  description = "EKS cluster control plane ENI additional security group" # GroupDescription: ASCII only (AWS API 제약)
  vpc_id      = aws_vpc.this.id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${local.name}-eks-cluster-sg"
  }
}

resource "aws_security_group" "kafka" {
  name        = "${local.name}-kafka-sg"
  # 인바운드 규칙은 eks 모듈에서 EKS 자동 생성 cluster_security_group_id를 소스로 추가한다.
  description = "MSK (Kafka) broker access security group" # GroupDescription: ASCII only (AWS API 제약)
  vpc_id      = aws_vpc.this.id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${local.name}-kafka-sg"
  }
}

resource "aws_security_group" "vector_db" {
  name        = "${local.name}-vector-db-sg"
  # 인바운드 규칙은 eks 모듈에서 EKS 자동 생성 cluster_security_group_id를 소스로 추가한다.
  # OpenSearch는 안 쓰기로 결정해 443 규칙은 뺐다 (RDS Postgres 5432만 사용).
  description = "Vector DB (RDS Postgres + pgvector) access security group" # GroupDescription: ASCII only (AWS API 제약)
  vpc_id      = aws_vpc.this.id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${local.name}-vector-db-sg"
  }
}
