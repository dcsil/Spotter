# DNS name of the Application Load Balancer.
output "alb_dns_name" {
  description = "DNS name of the Application Load Balancer"
  value       = aws_lb.main.dns_name
}

# ARN of the backend target group used by ECS.
output "target_group_arn" {
  description = "ARN of the ALB target group for ECS"
  value       = aws_lb_target_group.backend.arn
}

# Security group ID of the ALB.
output "alb_security_group_id" {
  description = "Security group ID of the ALB"
  value       = aws_security_group.alb.id
}

# ARN of the HTTP listener.
output "alb_listener_arn" {
  description = "ARN of the ALB HTTP listener"
  value       = aws_lb_listener.http.arn
}
