# CloudFront distribution domain name for the frontend.
output "cloudfront_domain_name" {
  description = "CloudFront distribution domain name"
  value       = aws_cloudfront_distribution.frontend.domain_name
}

# CloudFront distribution ID for cache invalidations.
output "distribution_id" {
  description = "CloudFront distribution ID"
  value       = aws_cloudfront_distribution.frontend.id
}

# S3 bucket ID for the frontend.
output "s3_bucket_id" {
  description = "S3 bucket ID for the frontend"
  value       = aws_s3_bucket.frontend.id
}

# S3 bucket name for the frontend.
output "s3_bucket_name" {
  description = "S3 bucket name for the frontend"
  value       = aws_s3_bucket.frontend.bucket
}
