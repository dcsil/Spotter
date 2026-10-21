# Non-secret Spotter settings. Secrets and Supabase project values are passed as TF_VAR_* by CI.
project     = "spotter"
environment = "prod"
region      = "ca-central-1"

# Separate range from RollCall's 10.0.0.0/16 in case the VPCs are ever peered.
vpc_cidr = "10.20.0.0/16"

# One task keeps cost down and avoids two tasks running migrations at once.
backend_desired_count = 1

github_allowed_subjects = [
  "repo:dcsil/Spotter:ref:refs/heads/main",
  "repo:dcsil/Spotter:ref:refs/tags/v*",
]

custom_domain_name  = "totallynotspying.ca"
backend_domain_name = "api.totallynotspying.ca"
acm_certificate_arn = "arn:aws:acm:us-east-1:431636668605:certificate/7ba5cd5b-1cd9-4ed3-a061-3a3cb38c657a"
alb_certificate_arn = "arn:aws:acm:ca-central-1:431636668605:certificate/f0f8dbba-323b-4e6e-8fc3-83c61e0f0262"

snapshot_retention_days = 30
