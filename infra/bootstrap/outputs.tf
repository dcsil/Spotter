# Name of the S3 bucket that holds Terraform state.
output "state_bucket_name" {
  description = "S3 bucket holding Terraform state"
  value       = aws_s3_bucket.tf_state.bucket
}

# Name of the DynamoDB table used for Terraform state locking.
output "lock_table_name" {
  description = "DynamoDB table used for Terraform state locking"
  value       = aws_dynamodb_table.tf_lock.name
}
