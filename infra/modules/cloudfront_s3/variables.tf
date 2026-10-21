# Project name used in resource naming.
variable "project" {
  type = string
}

# Environment name used in resource naming.
variable "environment" {
  type = string
}

# DNS name of the backend ALB used as the API origin.
variable "alb_dns_name" {
  description = "DNS name of the backend ALB"
  type        = string
}

# Optional custom domain name (e.g., totallynotspying.ca).
variable "custom_domain_name" {
  description = "Optional custom domain name for the CloudFront distribution"
  type        = string
  default     = null
}

# ACM certificate ARN in us-east-1 for the custom domain.
variable "acm_certificate_arn" {
  description = "ARN of the ACM certificate in us-east-1 for the custom domain"
  type        = string
  default     = null
}

# Optional custom backend domain for the ALB origin (e.g., api.totallynotspying.ca) enabling HTTPS.
variable "backend_domain_name" {
  description = "Optional custom domain name for the ALB origin enabling end-to-end HTTPS"
  type        = string
  default     = null
}
