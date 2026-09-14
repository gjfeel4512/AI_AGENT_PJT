output "vpc_id" {
  description = "생성된 VPC의 ID"
  value       = aws_vpc.this.id
}

output "public_subnet_ids" {
  description = "퍼블릭 서브넷 ID 목록"
  value       = aws_subnet.public[*].id
}

output "private_subnet_ids" {
  description = "프라이빗 서브넷 ID 목록 (EKS 노드, MSK, 벡터DB, Airflow가 여기 위치)"
  value       = aws_subnet.private[*].id
}

output "eks_cluster_security_group_id" {
  description = "EKS 클러스터용 보안그룹 ID"
  value       = aws_security_group.eks_cluster.id
}

output "kafka_security_group_id" {
  description = "MSK(Kafka)용 보안그룹 ID"
  value       = aws_security_group.kafka.id
}

output "vector_db_security_group_id" {
  description = "벡터DB용 보안그룹 ID"
  value       = aws_security_group.vector_db.id
}
