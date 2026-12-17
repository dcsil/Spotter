terraform {
  required_providers {
    aws = {
      source                = "hashicorp/aws"
      configuration_aliases = [aws.us_east_1]
    }
  }
}

# ACM certificate for CloudFront; CloudFront only accepts certificates from us-east-1.
resource "aws_acm_certificate" "this" {
  provider          = aws.us_east_1
  domain_name       = var.domain_name
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

# Waits until the validation CNAME exists in DNS and ACM issues the certificate.
resource "aws_acm_certificate_validation" "this" {
  provider                = aws.us_east_1
  certificate_arn         = aws_acm_certificate.this.arn
  validation_record_fqdns = [for o in aws_acm_certificate.this.domain_validation_options : o.resource_record_name]
}

# Private S3 bucket for the built site files.
resource "aws_s3_bucket" "site" {
  bucket_prefix = "${var.project}-${var.environment}-beta-site-"
  force_destroy = true
}

# Block all public access; CloudFront OAC will read the bucket.
resource "aws_s3_bucket_public_access_block" "site" {
  bucket = aws_s3_bucket.site.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "site" {
  bucket = aws_s3_bucket.site.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# Origin Access Control so CloudFront can access the private S3 bucket.
resource "aws_cloudfront_origin_access_control" "site" {
  name                              = "${var.project}-${var.environment}-beta-site-oac"
  description                       = "OAC for beta site S3 bucket"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# IAM policy document allowing only this distribution to read objects from the bucket.
data "aws_iam_policy_document" "site_bucket_policy" {
  statement {
    sid    = "AllowCloudFrontOAC"
    effect = "Allow"
    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.site.arn}/*"]
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.site.arn]
    }
  }
}

# Attach the OAC-based bucket policy.
resource "aws_s3_bucket_policy" "site" {
  bucket     = aws_s3_bucket.site.id
  policy     = data.aws_iam_policy_document.site_bucket_policy.json
  depends_on = [aws_s3_bucket_public_access_block.site]
}

# AWS-managed cache policy optimized for S3 static assets.
data "aws_cloudfront_cache_policy" "s3" {
  name = "Managed-CachingOptimized"
}

# CloudFront Function that maps directory URLs (/setup/) to their index.html.
resource "aws_cloudfront_function" "dir_index" {
  name    = "${var.project}-${var.environment}-beta-site-dir-index"
  runtime = "cloudfront-js-2.0"
  comment = "Map directory URLs to index.html for a static multi-page site"
  publish = true
  code    = <<-EOF
function handler(event) {
    var r = event.request;
    if (r.uri.endsWith("/")) r.uri += "index.html";
    else if (!r.uri.includes(".")) r.uri += "/index.html";
    return r;
}
  EOF
}

# CloudFront distribution serving the site from S3 on the custom domain.
resource "aws_cloudfront_distribution" "site" {
  enabled             = true
  is_ipv6_enabled     = true
  comment             = "${var.project}-${var.environment} beta site"
  default_root_object = "index.html"
  price_class         = "PriceClass_100"
  aliases             = [var.domain_name]

  origin {
    domain_name              = aws_s3_bucket.site.bucket_regional_domain_name
    origin_id                = "S3-site"
    origin_access_control_id = aws_cloudfront_origin_access_control.site.id
  }

  default_cache_behavior {
    allowed_methods        = ["GET", "HEAD", "OPTIONS"]
    cached_methods         = ["GET", "HEAD"]
    target_origin_id       = "S3-site"
    viewer_protocol_policy = "redirect-to-https"
    cache_policy_id        = data.aws_cloudfront_cache_policy.s3.id
    compress               = true

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.dir_index.arn
    }
  }

  # S3 returns 403 for missing keys on a private bucket; serve the custom 404 page for both.
  custom_error_response {
    error_code            = 403
    response_code         = 404
    response_page_path    = "/404.html"
    error_caching_min_ttl = 60
  }

  custom_error_response {
    error_code            = 404
    response_code         = 404
    response_page_path    = "/404.html"
    error_caching_min_ttl = 60
  }

  # No geo restrictions.
  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    acm_certificate_arn      = aws_acm_certificate_validation.this.certificate_arn
    ssl_support_method       = "sni-only"
    minimum_protocol_version = "TLSv1.2_2021"
  }

  tags = {
    Name = "${var.project}-${var.environment}-beta-site-cdn"
  }
}
