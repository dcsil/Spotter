# Project name used in resource tags.
variable "project" {
  description = "Project name used for resource tags"
  type        = string
}

# Environment name, e.g., prod.
variable "environment" {
  description = "Environment name (e.g., prod)"
  type        = string
}

# CIDR block for the VPC.
variable "vpc_cidr" {
  description = "CIDR block for the VPC"
  type        = string
  default     = "10.0.0.0/16"
}

# Number of public subnets to create across availability zones.
variable "public_subnet_count" {
  description = "Number of public subnets to create across availability zones"
  type        = number
  default     = 2
}
