output "github_actions_role_arn" {
  description = "GitHub Actions 워크플로우의 aws-actions/configure-aws-credentials role-to-assume에 쓸 ARN"
  value       = aws_iam_role.github_actions.arn
}
