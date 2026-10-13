variable "project_name" {
  description = "리소스 이름 프리픽스로 쓰이는 프로젝트 이름 (예: dartline)"
  type        = string
}

variable "environment" {
  description = "배포 환경 (dev, prod)"
  type        = string
}

variable "vpc_cidr" {
  description = "VPC CIDR 블록"
  type        = string
  default     = "10.20.0.0/16"
}

variable "azs" {
  description = <<-EOT
    사용할 가용영역(AZ) 목록. 2개 이상 권장 (EKS/MSK 멀티 AZ 요건).
    us-west-1은 AZ가 2개뿐이고(a, c — b는 대부분 계정에 없음), 그중 AZ-ID usw1-az2는
    EKS 클러스터 서브넷으로 쓸 수 없다는 제약이 있다(AWS 계정마다 letter<->AZ-ID 매핑이
    달라서 미리 어떤 letter가 걸릴지 특정할 수 없음). terraform apply 시
    UnsupportedAvailabilityZoneException이 나면 이 목록의 AZ를 다른 조합으로 바꿀 것.
  EOT
  type        = list(string)
  default     = ["us-west-1a", "us-west-1c"]
}

variable "public_subnet_cidrs" {
  description = "퍼블릭 서브넷 CIDR 목록 (azs와 순서/개수 일치)"
  type        = list(string)
  default     = ["10.20.0.0/24", "10.20.1.0/24"]
}

variable "private_subnet_cidrs" {
  description = "프라이빗 서브넷 CIDR 목록 (EKS 노드, MSK, RDS 등이 위치) (azs와 순서/개수 일치)"
  type        = list(string)
  default     = ["10.20.10.0/24", "10.20.11.0/24"]
}

variable "single_nat_gateway" {
  description = "true면 NAT Gateway를 1개만 만들어 비용을 절약 (dev 권장). false면 AZ마다 1개씩 (prod 권장, 고가용성)"
  type        = bool
  default     = true
}
