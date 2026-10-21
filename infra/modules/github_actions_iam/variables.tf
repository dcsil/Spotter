# Project name used in resource naming.
variable "project" {
  type = string
}

# Environment name used in resource naming.
variable "environment" {
  type = string
}

# GitHub OIDC subject claims allowed to assume the role.
variable "allowed_subjects" {
  description = "GitHub Actions subjects allowed to assume the role"
  type        = list(string)
  default     = ["repo:dcsil*/RollCall*:*"]
}
