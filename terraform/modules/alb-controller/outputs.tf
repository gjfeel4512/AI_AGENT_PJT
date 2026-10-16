output "role_arn" {
  description = "k8s ServiceAccount(aws-load-balancer-controller) annotation(eks.amazonaws.com/role-arn)에 쓸 ARN"
  value       = aws_iam_role.alb_controller.arn
}

output "security_group_id" {
  description = "Ingress 매니페스트의 alb.ingress.kubernetes.io/security-groups에 쓸 ID"
  value       = aws_security_group.agent_api_alb.id
}
