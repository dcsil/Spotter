output "api_url" {
  description = "Public API URL once DNS points at the ALB"
  value       = "https://${var.backend_domain_name}"
}

output "alb_dns_name" {
  description = "ALB DNS name; point api.<domain> at it (CNAME in Cloudflare, DNS-only)"
  value       = module.alb.alb_dns_name
}

output "ecr_repository_url" {
  description = "Backend ECR repository URL"
  value       = module.ecs.ecr_repository_url
}

output "ecs_cluster_name" {
  description = "ECS cluster name"
  value       = module.ecs.cluster_name
}

output "ecs_service_name" {
  description = "ECS backend service name"
  value       = module.ecs.service_name
}

output "snapshot_bucket_name" {
  description = "Incident snapshot bucket"
  value       = aws_s3_bucket.snapshots.bucket
}

output "github_actions_role_arn" {
  description = "Role for the AWS_ROLE_ARN secret in GitHub"
  value       = aws_iam_role.github_actions.arn
}
