# Private S3 bucket for the built frontend files.
resource "aws_s3_bucket" "frontend" {
  bucket_prefix = "${var.project}-${var.environment}-frontend-"
  force_destroy = true
}

# Block all public access; CloudFront OAC will read the bucket.
resource "aws_s3_bucket_public_access_block" "frontend" {
  bucket = aws_s3_bucket.frontend.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Origin Access Control so CloudFront can access the private S3 bucket.
resource "aws_cloudfront_origin_access_control" "frontend" {
  name                              = "${var.project}-${var.environment}-oac"
  description                       = "OAC for frontend S3 bucket"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# IAM policy document allowing only CloudFront to read objects from the bucket.
data "aws_iam_policy_document" "frontend_bucket_policy" {
  statement {
    sid    = "AllowCloudFrontOAC"
    effect = "Allow"
    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.frontend.arn}/*"]
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.frontend.arn]
    }
  }
}

# Attach the OAC-based bucket policy.
resource "aws_s3_bucket_policy" "frontend" {
  bucket     = aws_s3_bucket.frontend.id
  policy     = data.aws_iam_policy_document.frontend_bucket_policy.json
  depends_on = [aws_s3_bucket_public_access_block.frontend]
}

# AWS-managed cache policy optimized for S3 static assets.
data "aws_cloudfront_cache_policy" "s3" {
  name = "Managed-CachingOptimized"
}

# AWS-managed cache policy that disables caching for API requests.
data "aws_cloudfront_cache_policy" "disabled" {
  name = "Managed-CachingDisabled"
}

# AWS-managed origin request policy for S3 origins.
data "aws_cloudfront_origin_request_policy" "s3" {
  name = "Managed-CORS-S3Origin"
}

# Custom origin request policy to forward headers needed by the backend.
resource "aws_cloudfront_origin_request_policy" "api" {
  name    = "${var.project}-${var.environment}-api-forward"
  comment = "Forward required headers for API requests"

  headers_config {
    header_behavior = "whitelist"
    headers {
      items = ["Authorization", "Content-Type", "Origin", "Access-Control-Request-Headers", "Access-Control-Request-Method", "X-Worker-Key"]
    }
  }
  cookies_config {
    cookie_behavior = "none"
  }
  query_strings_config {
    query_string_behavior = "all"
  }
}

# CloudFront distribution serving the SPA and proxying API/health to the ALB.
resource "aws_cloudfront_distribution" "frontend" {
  enabled             = true
  is_ipv6_enabled     = true
  comment             = "${var.project}-${var.environment} frontend"
  default_root_object = "index.html"
  price_class         = "PriceClass_100"

  # Custom domain aliases if configured.
  aliases = var.custom_domain_name != null ? [var.custom_domain_name, "www.${var.custom_domain_name}"] : []

  # S3 origin for the static frontend.
  origin {
    domain_name              = aws_s3_bucket.frontend.bucket_regional_domain_name
    origin_id                = "S3-frontend"
    origin_access_control_id = aws_cloudfront_origin_access_control.frontend.id
  }

  # ALB origin for backend API and health checks (HTTPS if custom domain configured).
  origin {
    domain_name = var.backend_domain_name != null ? var.backend_domain_name : var.alb_dns_name
    origin_id   = "ALB-backend"

    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = var.backend_domain_name != null ? "https-only" : "http-only"
      origin_ssl_protocols   = ["TLSv1.2"]
    }
  }

  # Default behavior serves static files from S3 and rewrites SPA routes.
  default_cache_behavior {
    allowed_methods          = ["GET", "HEAD", "OPTIONS"]
    cached_methods           = ["GET", "HEAD"]
    target_origin_id         = "S3-frontend"
    viewer_protocol_policy   = "redirect-to-https"
    cache_policy_id          = data.aws_cloudfront_cache_policy.s3.id
    origin_request_policy_id = data.aws_cloudfront_origin_request_policy.s3.id

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.spa_rewrite.arn
    }
  }

  # Route /health to the ALB with no caching.
  ordered_cache_behavior {
    path_pattern             = "/health"
    allowed_methods          = ["GET", "HEAD", "OPTIONS"]
    cached_methods           = ["GET", "HEAD"]
    target_origin_id         = "ALB-backend"
    viewer_protocol_policy   = "redirect-to-https"
    cache_policy_id          = data.aws_cloudfront_cache_policy.disabled.id
    origin_request_policy_id = aws_cloudfront_origin_request_policy.api.id
  }

  # Route /api/* to the ALB with no caching and required headers forwarded.
  ordered_cache_behavior {
    path_pattern             = "/api/*"
    allowed_methods          = ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"]
    cached_methods           = ["GET", "HEAD"]
    target_origin_id         = "ALB-backend"
    viewer_protocol_policy   = "redirect-to-https"
    cache_policy_id          = data.aws_cloudfront_cache_policy.disabled.id
    origin_request_policy_id = aws_cloudfront_origin_request_policy.api.id
  }

  # Route /v1/* (the Spotter API) to the ALB with no caching and required headers forwarded.
  ordered_cache_behavior {
    path_pattern             = "/v1/*"
    allowed_methods          = ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"]
    cached_methods           = ["GET", "HEAD"]
    target_origin_id         = "ALB-backend"
    viewer_protocol_policy   = "redirect-to-https"
    cache_policy_id          = data.aws_cloudfront_cache_policy.disabled.id
    origin_request_policy_id = aws_cloudfront_origin_request_policy.api.id
  }

  # No geo restrictions.
  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  # Use custom ACM certificate if supplied, otherwise fall back to default CloudFront certificate.
  viewer_certificate {
    cloudfront_default_certificate = var.acm_certificate_arn == null
    acm_certificate_arn            = var.acm_certificate_arn
    ssl_support_method             = var.acm_certificate_arn != null ? "sni-only" : null
    minimum_protocol_version       = var.acm_certificate_arn != null ? "TLSv1.2_2021" : null
  }

  tags = {
    Name = "${var.project}-${var.environment}-cdn"
  }
}

# CloudFront Function that rewrites client-side routes to index.html.
resource "aws_cloudfront_function" "spa_rewrite" {
  name    = "${var.project}-${var.environment}-spa-rewrite"
  runtime = "cloudfront-js-2.0"
  comment = "Rewrite non-asset, non-API requests to index.html for SPA routing"
  publish = true
  code    = <<-EOF
function handler(event) {
    var request = event.request;
    var uri = request.uri;
    if (uri !== "/index.html" && !uri.includes(".")) {
        request.uri = "/index.html";
    }
    return request;
}
  EOF
}
