# Bedrock resources; the content bucket is managed by infra/main.tf.
data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}
data "aws_s3_bucket" "content" {
  bucket = "pi-assistant-content-${data.aws_caller_identity.current.account_id}"
}

locals {
  name       = "pi-assistant-dev"
  bucket_arn = data.aws_s3_bucket.content.arn
  kb_arn     = "arn:${data.aws_partition.current.partition}:bedrock:us-east-1:${data.aws_caller_identity.current.account_id}:knowledge-base/*"
  sources = {
    manual = {
      prefix = "retrieval/dev/manual/"
    }
    authority = {
      prefix = "retrieval/dev/authority/"
    }
  }
}

resource "aws_iam_role" "knowledge_base" {
  name = "AmazonBedrockExecutionRoleForKB-PIDev"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "bedrock.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        ArnLike      = { "aws:SourceArn" = local.kb_arn }
      }
    }]
  })
}

resource "aws_iam_role_policy" "source_read" {
  name = "PIDevelopmentRetrievalReadOnly"
  role = aws_iam_role.knowledge_base.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "LocateSourceBucket"
        Effect   = "Allow"
        Action   = ["s3:GetBucketLocation"]
        Resource = local.bucket_arn
      },
      {
        Sid      = "ListSourceBucketForConnectorDiscovery"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = local.bucket_arn
      },
      {
        Sid      = "ReadSelectedSourcesAndSidecars"
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = [for source in local.sources : "${local.bucket_arn}/${source.prefix}*"]
        Condition = {
          StringEquals = { "aws:ResourceAccount" = data.aws_caller_identity.current.account_id }
        }
      }
    ]
  })
}

resource "aws_bedrockagent_knowledge_base" "development" {
  name        = local.name
  description = "Development retrieval over draft agency chapters and collected authorities; not approved operating guidance."
  role_arn    = aws_iam_role.knowledge_base.arn
  knowledge_base_configuration {
    type = "MANAGED"
    managed_knowledge_base_configuration {
      embedding_model_type = "MANAGED"
    }
  }
  depends_on = [aws_iam_role_policy.source_read]
}

resource "aws_bedrockagent_data_source" "development" {
  for_each             = local.sources
  knowledge_base_id    = aws_bedrockagent_knowledge_base.development.id
  name                 = "${local.name}-${each.key}"
  description          = "Development-only ${each.key} content from ${each.value.prefix}; sync on demand."
  data_deletion_policy = "DELETE"

  data_source_configuration {
    type = "MANAGED_KNOWLEDGE_BASE_CONNECTOR"
    managed_knowledge_base_connector_configuration {
      connector_parameters = jsonencode({
        type    = "S3"
        version = "1"
        connectionConfiguration = {
          bucketName           = data.aws_s3_bucket.content.id
          bucketOwnerAccountId = data.aws_caller_identity.current.account_id
        }
        filterConfiguration = {
          inclusionPrefixes      = [each.value.prefix]
          maxFileSizeInMegaBytes = "10"
        }
        aclEnabled = false
      })
      media_extraction_configuration {
        image_extraction_configuration {
          image_extraction_status = "ENABLED"
        }
      }
      deletion_protection_configuration {
        deletion_protection_status    = "ENABLED"
        deletion_protection_threshold = 15
      }
    }
  }
}
