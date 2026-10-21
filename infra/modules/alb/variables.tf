# Project name used in resource naming.
variable "project" {
  type = string
}

# Environment name used in resource naming.
variable "environment" {
  type = string
}

# VPC ID where the ALB and target group are created.
variable "vpc_id" {
  description = "VPC ID"
  type        = string
}

# Public subnet IDs for the ALB.
variable "public_subnet_ids" {
  description = "Public subnet IDs for the ALB"
  type        = list(string)
}

# Backend container port used by the target group and health checks.
variable "container_port" {
  description = "Backend container port"
  type        = number
  default     = 8000
}

# Optional ACM certificate ARN in the ALB's region for HTTPS.
variable "certificate_arn" {
  description = "ARN of the ACM certificate for the ALB HTTPS listener"
  type        = string
  default     = null
}
