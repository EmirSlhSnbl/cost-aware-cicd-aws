output "target_group_arn" {
  description = "Dinleyici hazir olduktan sonra kullanilabilir."
  value       = aws_lb_target_group.app.arn
  depends_on  = [aws_lb_listener.http]
}

output "dns_name" {
  value = aws_lb.this.dns_name
}