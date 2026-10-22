# ARN of the IAM role GitHub Actions assumes during deployments.
output "role_arn" {
  description = "ARN of the IAM role for GitHub Actions"
  value       = aws_iam_role.github_actions.arn
}
