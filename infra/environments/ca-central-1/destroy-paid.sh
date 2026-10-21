#!/usr/bin/env bash
# DEFAULT TEARDOWN: removes what costs money while idle, keeps the free pieces.
#
# Removes: ALB, ECS cluster/service/task definitions, ECR repository, CloudWatch logs, Secrets Manager secrets.
# Keeps:   CloudFront and its certificate, frontend and snapshot buckets, VPC, IAM roles, the state bucket.

set -euo pipefail
cd "$(dirname "$0")"

export AWS_PROFILE="${AWS_PROFILE:-totally-spies_moaz}"

set -a
# shellcheck source=../../../.env
source "${SPOTTER_ENV:-../../../.env}"
set +a
export TF_VAR_database_url="$DATABASE_URL" TF_VAR_direct_url="$DIRECT_URL" \
  TF_VAR_supabase_url="$SUPABASE_URL" TF_VAR_supabase_jwks_url="$SUPABASE_JWKS_URL" \
  TF_VAR_supabase_publishable_key="$SUPABASE_PUBLISHABLE_KEY" TF_VAR_worker_api_key="$WORKER_API_KEY" \
  TF_VAR_supervisor_email="$SUPERVISOR_EMAIL"

terraform destroy \
  -target=module.alb \
  -target=module.ecs \
  -target=aws_secretsmanager_secret.backend
