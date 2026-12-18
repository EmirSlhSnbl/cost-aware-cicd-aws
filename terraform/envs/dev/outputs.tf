output "ecr_repository_url" {
  value = module.ecr.repository_url
}

output "ecs_cluster_name" {
  value = module.ecs.cluster_name
}

output "ecs_service_name" {
  value = module.ecs.service_name
}
output "deployed_image_tag" {
  value = var.image_tag
}

output "alb_dns_name" {
  value = try(module.alb[0].dns_name, null)
}

output "rds_endpoint" {
  value = try(module.rds[0].endpoint, null)
}

output "assets_bucket" {
  value = try(module.storage[0].assets_bucket, null)
}

output "orders_table" {
  value = try(module.storage[0].orders_table, null)
}