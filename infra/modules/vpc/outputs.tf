# ID of the created VPC.
output "vpc_id" {
  description = "VPC ID"
  value       = aws_vpc.main.id
}

# IDs of the public subnets.
output "public_subnet_ids" {
  description = "IDs of the public subnets"
  value       = aws_subnet.public[*].id
}

# Availability zones assigned to each subnet.
output "availability_zones" {
  description = "Availability zones used for the subnets"
  value       = aws_subnet.public[*].availability_zone
}
