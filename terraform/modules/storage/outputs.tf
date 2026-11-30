output "assets_bucket" {
  value = aws_s3_bucket.assets.bucket
}

output "orders_table" {
  value = aws_dynamodb_table.orders.name
}