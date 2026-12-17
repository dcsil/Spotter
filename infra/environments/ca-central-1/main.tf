data "aws_caller_identity" "current" {}

locals {
  name       = "${var.project}-${var.environment}"
  account_id = data.aws_caller_identity.current.account_id
}

module "vpc" {
  source      = "../../modules/vpc"
  project     = var.project
  environment = var.environment
  vpc_cidr    = var.vpc_cidr
}

module "alb" {
  source            = "../../modules/alb"
  project           = var.project
  environment       = var.environment
  vpc_id            = module.vpc.vpc_id
  public_subnet_ids = module.vpc.public_subnet_ids
  certificate_arn   = var.alb_certificate_arn
}

module "ecs" {
  source                = "../../modules/ecs"
  project               = var.project
  environment           = var.environment
  vpc_id                = module.vpc.vpc_id
  public_subnet_ids     = module.vpc.public_subnet_ids
  target_group_arn      = module.alb.target_group_arn
  alb_security_group_id = module.alb.alb_security_group_id
  image_tag             = var.backend_image_tag
  desired_count         = var.backend_desired_count
  secrets               = { for name, s in aws_secretsmanager_secret_version.backend : name => s.arn }
  environment_variables = {
    SUPABASE_URL      = var.supabase_url
    SUPABASE_JWKS_URL = var.supabase_jwks_url
    SUPERVISOR_EMAIL  = var.supervisor_email
    # The dashboard runs on-prem as a desktop app; these are the browser origins it may call from.
    CORS_ORIGINS = jsonencode(var.cors_origins)
    # Registration responses quote these media URLs. They are informational only, but explicit here so
    # they can change without a backend redeploy once the on-prem gateway has a stable address.
    MEDIA_WHIP_URL = var.media_whip_url
    MEDIA_RTSP_URL = var.media_rtsp_url
    # Blank endpoint means AWS S3; credentials come from the task role.
    S3_ENDPOINT_URL = ""
    S3_REGION       = var.region
    S3_BUCKET       = aws_s3_bucket.snapshots.bucket
  }
}

# Public beta site (docs) on S3 + CloudFront; the cert lives in us-east-1 as CloudFront requires.
module "beta_site" {
  source      = "../../modules/static_site"
  project     = var.project
  environment = var.environment
  domain_name = var.beta_site_domain

  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
}

# The dashboard moved off CloudFront and runs on-prem, so the CDN and its wiring are gone.
# The old frontend bucket is kept (with its files) but serves nothing; nothing reads it.
moved {
  from = module.cloudfront_s3.aws_s3_bucket.frontend
  to   = aws_s3_bucket.frontend
}

moved {
  from = module.cloudfront_s3.aws_s3_bucket_public_access_block.frontend
  to   = aws_s3_bucket_public_access_block.frontend
}

resource "aws_s3_bucket" "frontend" {
  bucket_prefix = "${var.project}-${var.environment}-frontend-"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "frontend" {
  bucket = aws_s3_bucket.frontend.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Backend secrets. Values come from TF_VAR_* in CI, never from committed files.
locals {
  backend_secrets = {
    DATABASE_URL             = var.database_url
    DIRECT_URL               = var.direct_url
    SUPABASE_PUBLISHABLE_KEY = var.supabase_publishable_key
    WORKER_API_KEY           = var.worker_api_key
    DRONE_AGENT_KEY          = var.drone_agent_key
  }
}

resource "aws_secretsmanager_secret" "backend" {
  for_each                = toset(["DATABASE_URL", "DIRECT_URL", "SUPABASE_PUBLISHABLE_KEY", "WORKER_API_KEY", "DRONE_AGENT_KEY"])
  name                    = "${var.project}/${var.environment}/${lower(replace(each.key, "_", "-"))}"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "backend" {
  for_each      = aws_secretsmanager_secret.backend
  secret_id     = each.value.id
  secret_string = local.backend_secrets[each.key]
}

# Private bucket for incident snapshots. Only the backend task reads and writes it.
resource "aws_s3_bucket" "snapshots" {
  bucket = "${local.name}-snapshots-${local.account_id}"
}

resource "aws_s3_bucket_public_access_block" "snapshots" {
  bucket                  = aws_s3_bucket.snapshots.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "snapshots" {
  bucket = aws_s3_bucket.snapshots.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "snapshots" {
  bucket = aws_s3_bucket.snapshots.id
  rule {
    id     = "expire-snapshots"
    status = "Enabled"
    filter {}
    expiration {
      days = var.snapshot_retention_days
    }
  }
}

# The ECS module creates the task role without permissions; grant it the snapshot bucket only.
resource "aws_iam_role_policy" "task_snapshots" {
  name = "${local.name}-snapshots"
  role = "${local.name}-ecs-task"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${aws_s3_bucket.snapshots.arn}/*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = aws_s3_bucket.snapshots.arn
      },
    ]
  })
  depends_on = [module.ecs]
}

# GitHub Actions deploy role for this repo only. The account's GitHub OIDC provider is a
# singleton (one per account), so it is looked up rather than created.
data "aws_iam_openid_connect_provider" "github" {
  url = "https://token.actions.githubusercontent.com"
}

resource "aws_iam_role" "github_actions" {
  name = "${local.name}-github-actions"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = data.aws_iam_openid_connect_provider.github.arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = { "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com" }
        StringLike   = { "token.actions.githubusercontent.com:sub" = var.github_allowed_subjects }
      }
    }]
  })
}

resource "aws_iam_role_policy" "github_actions_deploy" {
  name = "${local.name}-deploy"
  role = aws_iam_role.github_actions.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ServicesWithoutNameScoping"
        Effect   = "Allow"
        Action   = ["ec2:*", "elasticloadbalancing:*", "ecs:*", "logs:*", "cloudfront:*", "acm:DescribeCertificate", "acm:ListCertificates", "ecr:GetAuthorizationToken"]
        Resource = "*"
      },
      {
        Sid      = "BetaSiteCertificates"
        Effect   = "Allow"
        Action   = "acm:*"
        Resource = "arn:aws:acm:us-east-1:${local.account_id}:certificate/*"
      },
      {
        Sid      = "SpotterEcr"
        Effect   = "Allow"
        Action   = "ecr:*"
        Resource = "arn:aws:ecr:${var.region}:${local.account_id}:repository/${local.name}-*"
      },
      {
        Sid      = "SpotterBuckets"
        Effect   = "Allow"
        Action   = "s3:*"
        Resource = ["arn:aws:s3:::${local.name}-*", "arn:aws:s3:::${local.name}-*/*"]
      },
      {
        Sid      = "TerraformStateList"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = "arn:aws:s3:::spotter-tfstate-431636668605-cacentral1"
        Condition = {
          StringLike = { "s3:prefix" = ["spotter/*"] }
        }
      },
      {
        Sid      = "TerraformStateObjects"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource = "arn:aws:s3:::spotter-tfstate-431636668605-cacentral1/spotter/*"
      },
      {
        Sid      = "SpotterSecrets"
        Effect   = "Allow"
        Action   = "secretsmanager:*"
        Resource = "arn:aws:secretsmanager:${var.region}:${local.account_id}:secret:${var.project}/${var.environment}/*"
      },
      {
        Sid    = "SpotterRoles"
        Effect = "Allow"
        Action = [
          "iam:GetRole", "iam:CreateRole", "iam:DeleteRole", "iam:UpdateRole", "iam:UpdateAssumeRolePolicy",
          "iam:TagRole", "iam:UntagRole", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies",
          "iam:ListInstanceProfilesForRole", "iam:GetRolePolicy", "iam:PutRolePolicy", "iam:DeleteRolePolicy",
          "iam:AttachRolePolicy", "iam:DetachRolePolicy",
        ]
        Resource = "arn:aws:iam::${local.account_id}:role/${local.name}-*"
      },
      {
        Sid      = "ReadGitHubOidcProvider"
        Effect   = "Allow"
        Action   = "iam:GetOpenIDConnectProvider"
        Resource = data.aws_iam_openid_connect_provider.github.arn
      },
      {
        Sid      = "ServiceLinkedRoles"
        Effect   = "Allow"
        Action   = "iam:CreateServiceLinkedRole"
        Resource = "arn:aws:iam::${local.account_id}:role/aws-service-role/*"
      },
      {
        Sid       = "PassRoleToEcs"
        Effect    = "Allow"
        Action    = "iam:PassRole"
        Resource  = "arn:aws:iam::${local.account_id}:role/${local.name}-*"
        Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } }
      },
    ]
  })
}
