# AWS region for the state bucket.
variable "region" {
  description = "AWS region for the Terraform state resources"
  type        = string
  default     = "ca-central-1"
}

# Globally unique name for the Terraform state S3 bucket.
variable "state_bucket_name" {
  description = "Globally unique name for the Terraform state S3 bucket"
  type        = string
}
