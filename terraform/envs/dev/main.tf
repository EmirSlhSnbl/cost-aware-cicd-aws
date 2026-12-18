terraform {
  required_version = ">= 1.10.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project     = var.project
      Owner       = var.owner
      Environment = "dev"
      ManagedBy   = "terraform"
    }
  }
}

locals {
  name = "${var.project}-dev"
}

module "network" {
  source = "../../modules/network"

  name          = local.name
  app_port      = var.app_port
  allowed_cidrs = var.allowed_cidrs
}

module "ecr" {
  source = "../../modules/ecr"

  name = local.name
}

data "aws_iam_policy_document" "app_task_assume" {
  count = var.enable_storage ? 1 : 0

  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "app_task" {
  count              = var.enable_storage ? 1 : 0
  name               = "${local.name}-ecs-task"
  assume_role_policy = data.aws_iam_policy_document.app_task_assume[0].json
}

data "aws_iam_policy_document" "app_storage" {
  count = var.enable_storage ? 1 : 0

  statement {
    sid = "DynamoDBTaskTableAccess"
    actions = [
      "dynamodb:GetItem",
      "dynamodb:PutItem",
      "dynamodb:UpdateItem",
      "dynamodb:DeleteItem",
      "dynamodb:Query",
      "dynamodb:Scan",
    ]
    resources = [module.storage[0].orders_table_arn]
  }

  statement {
    sid       = "S3AssetsBucketList"
    actions   = ["s3:ListBucket"]
    resources = [module.storage[0].assets_bucket_arn]
  }

  statement {
    sid = "S3AssetsObjectAccess"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:DeleteObject",
    ]
    resources = ["${module.storage[0].assets_bucket_arn}/*"]
  }
}

resource "aws_iam_role_policy" "app_storage" {
  count  = var.enable_storage ? 1 : 0
  name   = "${local.name}-app-storage"
  role   = aws_iam_role.app_task[0].id
  policy = data.aws_iam_policy_document.app_storage[0].json
}

module "ecs" {
  source = "../../modules/ecs"

  name                 = local.name
  image_repository_url = module.ecr.repository_url
  image_tag            = var.image_tag
  subnet_ids           = module.network.public_subnet_ids
  security_group_id    = module.network.app_security_group_id
  app_port             = var.app_port
  desired_count        = var.desired_count
  cpu                  = 1024
  memory               = 2048
  environment = merge(
    var.chaos_unhealthy ? { CHAOS_UNHEALTHY = "1" } : {},
    var.enable_storage ? {
      AWS_REGION     = var.region
      DYNAMODB_TABLE = module.storage[0].orders_table
      S3_BUCKET      = module.storage[0].assets_bucket
    } : {}
  )
  task_role_arn    = var.enable_storage ? aws_iam_role.app_task[0].arn : null
  target_group_arn = var.enable_alb ? module.alb[0].target_group_arn : null
}

module "storage" {
  count  = var.enable_storage ? 1 : 0
  source = "../../modules/storage"

  name = local.name
}

module "rds" {
  count  = var.enable_rds ? 1 : 0
  source = "../../modules/rds"

  name                  = local.name
  vpc_id                = module.network.vpc_id
  subnet_ids            = module.network.public_subnet_ids
  app_security_group_id = module.network.app_security_group_id
}

module "alb" {
  count  = var.enable_alb ? 1 : 0
  source = "../../modules/alb"

  name                  = local.name
  vpc_id                = module.network.vpc_id
  subnet_ids            = module.network.public_subnet_ids
  app_security_group_id = module.network.app_security_group_id
  app_port              = var.app_port
  allowed_cidrs         = var.allowed_cidrs
}