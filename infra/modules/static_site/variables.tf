# Project name used in resource naming.
variable "project" {
  type = string
}

# Environment name used in resource naming.
variable "environment" {
  type = string
}

# Public domain the site is served from (e.g., beta.totallynotspying.ca).
variable "domain_name" {
  description = "Domain name for the site; DNS lives outside AWS (Cloudflare)"
  type        = string
}
