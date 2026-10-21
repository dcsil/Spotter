# URL of the backend ECR repository.
output "ecr_repository_url" {
  description = "URL of the backend ECR repository"
  value       = aws_ecr_repository.backend.repository_url
}

# Name of the ECS cluster.
output "cluster_name" {
  description = "Name of the ECS cluster"
  value       = aws_ecs_cluster.main.name
}

# Name of the ECS service.
output "service_name" {
  description = "Name of the ECS service"
  value       = aws_ecs_service.backend.name
}
