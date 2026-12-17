output "bucket_name" {
  description = "Private S3 bucket holding the built site"
  value       = aws_s3_bucket.site.bucket
}

output "distribution_id" {
  description = "CloudFront distribution ID, used for cache invalidations"
  value       = aws_cloudfront_distribution.site.id
}

output "cloudfront_domain" {
  description = "CloudFront domain name; point the site CNAME at it"
  value       = aws_cloudfront_distribution.site.domain_name
}

output "cert_validation_records" {
  description = "DNS records to create so ACM can validate the certificate"
  value = [
    for o in aws_acm_certificate.this.domain_validation_options : {
      name  = o.resource_record_name
      type  = o.resource_record_type
      value = o.resource_record_value
    }
  ]
}
