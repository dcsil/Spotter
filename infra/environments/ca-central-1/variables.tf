variable "project" {
  description = "Project name, used in every resource name"
  type        = string
}

variable "environment" {
  description = "Environment name"
  type        = string
}

variable "region" {
  description = "AWS region"
  type        = string
  default     = "ca-central-1"
}

variable "vpc_cidr" {
  description = "CIDR block for the VPC"
  type        = string
}

variable "backend_image_tag" {
  description = "Backend image tag to deploy; CI sets it to the release tag"
  type        = string
  default     = "latest"
}

variable "backend_desired_count" {
  description = "Number of backend tasks"
  type        = number
}

variable "github_allowed_subjects" {
  description = "GitHub OIDC subjects allowed to assume the deploy role"
  type        = list(string)
}

variable "backend_domain_name" {
  description = "Public API domain pointing at the ALB (api.totallynotspying.ca)"
  type        = string
}

variable "cors_origins" {
  description = "Browser origins the API accepts: the local dev server (5173) and the desktop app, which serves the built dashboard from http://localhost:4173"
  type        = list(string)
  default     = ["http://localhost:5173"]
}

variable "media_whip_url" {
  description = "Where drone adapters publish video (WHIP). MediaMTX is on-prem, so this is informational: adapters print their own guidance and workers use their own VIDEO_SOURCE_URL."
  type        = string
  default     = "http://localhost:8889"
}

variable "media_rtsp_url" {
  description = "Where video is read back (RTSP). Informational like media_whip_url; the media gateway is on-prem."
  type        = string
  default     = "rtsp://localhost:8554"
}

variable "alb_certificate_arn" {
  description = "ACM certificate in ca-central-1 for the ALB HTTPS listener"
  type        = string
}

variable "snapshot_retention_days" {
  description = "Days before incident snapshots are deleted"
  type        = number
}

variable "supabase_url" {
  description = "Supabase project URL"
  type        = string
}

variable "supabase_jwks_url" {
  description = "Supabase JWKS URL used to verify logins"
  type        = string
}

variable "supervisor_email" {
  description = "Email of the supervisor account allowed to use the dashboard"
  type        = string
}

variable "database_url" {
  description = "Supabase pooled connection string (runtime)"
  type        = string
  sensitive   = true
}

variable "direct_url" {
  description = "Supabase direct connection string (migrations)"
  type        = string
  sensitive   = true
}

variable "supabase_publishable_key" {
  description = "Supabase publishable key"
  type        = string
  sensitive   = true
}

variable "worker_api_key" {
  description = "Shared key the ML worker sends as X-Worker-Key"
  type        = string
  sensitive   = true
}

variable "drone_agent_key" {
  description = "Shared key drone adapters send as X-Agent-Key"
  type        = string
  sensitive   = true
}

variable "beta_site_domain" {
  description = "Public domain for the beta site (CNAME in Cloudflare, DNS-only)"
  type        = string
}
