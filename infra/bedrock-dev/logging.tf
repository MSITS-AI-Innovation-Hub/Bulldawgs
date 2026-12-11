locals {
  ingestion_log_group_name = "/aws/vendedlogs/bedrock/${local.name}/ingestion"
  ingestion_log_group_arn  = "arn:${data.aws_partition.current.partition}:logs:us-east-1:${data.aws_caller_identity.current.account_id}:log-group:${local.ingestion_log_group_name}"
}

resource "aws_kms_key" "ingestion_logs" {
  description             = "Encryption for development knowledge-base ingestion diagnostics"
  enable_key_rotation     = true
  deletion_window_in_days = 7
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "EnableAccountIAMPermissions"
        Effect    = "Allow"
        Principal = { AWS = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:root" }
        Action    = "kms:*"
        Resource  = "*"
      },
      {
        Sid       = "AllowSpecificCloudWatchLogGroup"
        Effect    = "Allow"
        Principal = { Service = "logs.us-east-1.amazonaws.com" }
        Action    = ["kms:Encrypt", "kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:DescribeKey"]
        Resource  = "*"
        Condition = { ArnEquals = { "kms:EncryptionContext:aws:logs:arn" = [local.ingestion_log_group_arn, local.chat_log_arn, local.api_log_arn] } }
      }
    ]
  })
}

resource "aws_kms_alias" "ingestion_logs" {
  name          = "alias/${local.name}-ingestion"
  target_key_id = aws_kms_key.ingestion_logs.key_id
}

resource "aws_cloudwatch_log_group" "ingestion" {
  name              = local.ingestion_log_group_name
  retention_in_days = 7
  kms_key_id        = aws_kms_key.ingestion_logs.arn
}

resource "aws_cloudwatch_log_delivery_source" "ingestion" {
  name         = "${local.name}-ingestion"
  log_type     = "APPLICATION_LOGS"
  resource_arn = aws_bedrockagent_knowledge_base.development.arn
}

resource "aws_cloudwatch_log_delivery_destination" "ingestion" {
  name          = "${local.name}-ingestion"
  output_format = "json"
  delivery_destination_configuration {
    destination_resource_arn = aws_cloudwatch_log_group.ingestion.arn
  }
}

resource "aws_cloudwatch_log_delivery" "ingestion" {
  delivery_source_name     = aws_cloudwatch_log_delivery_source.ingestion.name
  delivery_destination_arn = aws_cloudwatch_log_delivery_destination.ingestion.arn
}

output "ingestion_log_group" {
  value = aws_cloudwatch_log_group.ingestion.name
}
