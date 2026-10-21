# Project name used in resource naming.
variable "project" {
  type = string
}

# Environment name used in resource naming.
variable "environment" {
  type = string
}

# VPC ID where tasks run.
variable "vpc_id" {
  type = string
}

# Public subnet IDs where tasks are placed.
variable "public_subnet_ids" {
  type = list(string)
}

# Target group ARN for the ALB listener.
variable "target_group_arn" {
  type = string
}

# Security group ID of the ALB; used to allow ingress to tasks.
variable "alb_security_group_id" {
  type = string
}

# Docker image tag for the backend container.
variable "image_tag" {
  description = "Docker image tag for the backend container"
  type        = string
  default     = "latest"
}

# Backend container port.
variable "container_port" {
  type    = number
  default = 8000
}

# Number of Fargate tasks to keep running.
variable "desired_count" {
  description = "Number of Fargate tasks to keep running"
  type        = number
  default     = 2
}

# Fargate task CPU units.
variable "cpu" {
  type    = number
  default = 256
}

# Fargate task memory in MiB.
variable "memory" {
  type    = number
  default = 512
}

# Map of container env var names to Secrets Manager ARNs.
variable "secrets" {
  description = "Map of container env var names to Secrets Manager ARNs"
  type        = map(string)
  default     = {}
}

# Map of plain environment variables for the container.
variable "environment_variables" {
  description = "Map of plain environment variables for the container"
  type        = map(string)
  default     = {}
}
