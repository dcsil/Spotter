# Name of the S3 bucket that holds Terraform state.
output "state_bucket_name" {
  description = "S3 bucket holding Terraform state"
  value       = aws_s3_bucket.tf_state.bucket
}
