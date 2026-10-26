variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

# 2026-10-22 발견: 1.31은 2025-11-26에 Standard support가 끝나서 그 뒤로 계속
# Extended support 요금(시간당 $0.50, 하루 $12)이 추가로 붙고 있었음 - Cost Explorer로
# 확인한 실제 일일 EKS 비용(~$20)의 대부분이 이거였음(기본 컨트롤플레인 $2.4/일은 일부).
# 1.35는 2027-03-27까지 Standard support라 당분간 이 추가요금 없음.
# (AWS EKS 버전 수명: Standard 14개월 + Extended 12개월 = 총 26개월, 추가요금은 Extended 기간에만 붙음)
variable "kubernetes_version" {
  description = "EKS 컨트롤플레인 버전"
  type        = string
  default     = "1.35"
}

variable "private_subnet_ids" {
  description = "EKS 클러스터/Fargate 파드가 위치할 프라이빗 서브넷 ID 목록"
  type        = list(string)
}

variable "control_plane_security_group_id" {
  description = "클러스터 컨트롤플레인 ENI에 추가로 붙일 보안그룹 (network 모듈의 eks_cluster_security_group_id)"
  type        = string
}

variable "kafka_security_group_id" {
  description = "Fargate 파드(EKS 실제 cluster_security_group_id)에서 인바운드를 열어줄 Kafka 보안그룹"
  type        = string
}

variable "vector_db_security_group_id" {
  description = "Fargate 파드(EKS 실제 cluster_security_group_id)에서 인바운드를 열어줄 벡터DB 보안그룹"
  type        = string
}

variable "fargate_namespaces" {
  description = "Fargate 프로필이 담당할 네임스페이스 목록 (최대 5개, Fargate profile selector 제약)"
  type        = list(string)
  default     = ["default", "agent"]
}

variable "public_access_cidrs" {
  description = <<-EOT
    EKS API 서버 퍼블릭 엔드포인트에 접근 가능한 CIDR 목록. 기본값 0.0.0.0/0은 전체 인터넷에
    열려있다는 뜻 - IAM 인증(aws-auth/access entry)이 없으면 호출은 거부되지만, 그래도
    불필요하게 넓은 공격 표면이다. 팀원들의 실제 공인 IP/CIDR을 알면 envs/dev에서
    이 변수를 좁혀서 넘길 것. (2026-10-13 보안 리뷰에서 발견)
  EOT
  type        = list(string)
  default     = ["0.0.0.0/0"]
}
