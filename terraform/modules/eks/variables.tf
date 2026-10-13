variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "kubernetes_version" {
  description = "EKS 컨트롤플레인 버전"
  type        = string
  default     = "1.31"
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
