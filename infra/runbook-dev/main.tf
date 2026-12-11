# Runbook API: one Lambda behind an HTTP API, using the chat stack's Cognito pool.
# Build first: python scripts/build_runbook.py

terraform {
  required_version = ">= 1.10, < 2.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = "us-east-1"
}

# Inputs: see terraform.tfvars.example.
variable "knowledge_base_id" { type = string }
variable "guardrail_id" { type = string }
variable "guardrail_version" { type = string }
variable "user_pool_id" { type = string }
variable "client_id" { type = string }
variable "permissions_boundary_name" {
  description = "Name of an IAM permissions boundary policy required by the sandbox account, if any."
  type        = string
  default     = ""
}
variable "allowed_origins" {
  type    = list(string)
  default = ["http://localhost:5173", "http://localhost:3000"]
}

data "aws_caller_identity" "current" {}

data "aws_s3_bucket" "content" {
  bucket = "pi-assistant-content-${data.aws_caller_identity.current.account_id}"
}

locals {
  name       = "pi-assistant-dev-runbook"
  account    = data.aws_caller_identity.current.account_id
  bucket_arn = data.aws_s3_bucket.content.arn
  model_id   = "us.anthropic.claude-sonnet-4-6"
  profile    = "arn:aws:bedrock:us-east-1:${local.account}:inference-profile/${local.model_id}"
  function   = "arn:aws:lambda:us-east-1:${local.account}:function:${local.name}"
  zip        = "${path.module}/../../content/build/runbook.zip"
  routes     = ["form", "turn", "draft", "status", "list", "get", "save", "history"]
}

# Usage limits: monthly total and daily per user, updated conditionally; items expire.
resource "aws_dynamodb_table" "usage" {
  name         = "${local.name}-usage"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"
  attribute {
    name = "pk"
    type = "S"
  }
  ttl {
    attribute_name = "expires"
    enabled        = true
  }
}

# Runbook records and versions, keyed by user id; kept as the audit trail.
resource "aws_dynamodb_table" "docs" {
  name         = "${local.name}-docs"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"
  range_key    = "sk"
  attribute {
    name = "pk"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }
  point_in_time_recovery {
    enabled = true
  }
}

# Logs: 7 days; counts and ids only.
resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${local.name}"
  retention_in_days = 7
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/apigateway/${local.name}"
  retention_in_days = 7
}

# Lambda role, least privilege.
resource "aws_iam_role" "runbook" {
  name                 = "PIDevelopmentRunbook"
  permissions_boundary = var.permissions_boundary_name == "" ? null : "arn:aws:iam::${local.account}:policy/${var.permissions_boundary_name}"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy" "runbook" {
  name = "PIRunbookGenerator"
  role = aws_iam_role.runbook.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.lambda.arn}:*" },
      { Effect = "Allow", Action = ["s3:GetObject"], Resource = ["${local.bucket_arn}/retrieval/dev/manual/*", "${local.bucket_arn}/retrieval/dev/authority/*", "${local.bucket_arn}/retrieval/dev/runbook/index.json"] },
      { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = "${local.bucket_arn}/runbooks/dev/*" },
      { Effect = "Allow", Action = ["s3:ListBucket"], Resource = local.bucket_arn, Condition = { StringLike = { "s3:prefix" = ["runbooks/dev/*"] } } },
      { Effect = "Allow", Action = ["bedrock:Retrieve"], Resource = "arn:aws:bedrock:us-east-1:${local.account}:knowledge-base/${var.knowledge_base_id}" },
      { Effect = "Allow", Action = ["bedrock:ApplyGuardrail"], Resource = "arn:aws:bedrock:us-east-1:${local.account}:guardrail/${var.guardrail_id}" },
      # Sonnet 4.6 through the US inference profile.
      { Effect = "Allow", Action = ["bedrock:InvokeModel"], Resource = local.profile },
      {
        Effect    = "Allow", Action = ["bedrock:InvokeModel"]
        Resource  = [for region in ["us-east-1", "us-east-2", "us-west-2"] : "arn:aws:bedrock:${region}::foundation-model/anthropic.claude-sonnet-4-6"]
        Condition = { StringEquals = { "bedrock:InferenceProfileArn" = local.profile } }
      },
      { Effect = "Allow", Action = ["dynamodb:UpdateItem", "dynamodb:GetItem"], Resource = aws_dynamodb_table.usage.arn },
      { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query"], Resource = aws_dynamodb_table.docs.arn },
      { Effect = "Allow", Action = ["lambda:InvokeFunction"], Resource = local.function }
    ]
  })
}

# One function serves the API routes and the background draft job.
resource "aws_lambda_function" "runbook" {
  function_name    = local.name
  role             = aws_iam_role.runbook.arn
  handler          = "runbook_service.handler.handler"
  runtime          = "python3.12"
  filename         = local.zip
  source_code_hash = fileexists(local.zip) ? filebase64sha256(local.zip) : null
  memory_size      = 1024
  timeout          = 300
  lifecycle {
    precondition {
      condition     = fileexists(local.zip)
      error_message = "Build the Lambda ZIP first: python scripts/build_runbook.py from the repository root."
    }
  }
  environment {
    variables = {
      CONTENT_BUCKET    = data.aws_s3_bucket.content.id
      KNOWLEDGE_BASE_ID = var.knowledge_base_id
      GUARDRAIL_ID      = var.guardrail_id
      GUARDRAIL_VERSION = var.guardrail_version
      MODEL_ID          = local.model_id
      COGNITO_CLIENT_ID = var.client_id
      USAGE_TABLE       = aws_dynamodb_table.usage.name
      DOCS_TABLE        = aws_dynamodb_table.docs.name
    }
  }
  depends_on = [aws_iam_role_policy.runbook, aws_cloudwatch_log_group.lambda]
}

# No retries: a retry would repeat model calls.
resource "aws_lambda_function_event_invoke_config" "runbook" {
  function_name                = aws_lambda_function.runbook.function_name
  maximum_retry_attempts       = 0
  maximum_event_age_in_seconds = 600
}

# HTTP API; every route requires a Cognito access token.
resource "aws_apigatewayv2_api" "runbook" {
  name          = local.name
  protocol_type = "HTTP"
  cors_configuration {
    allow_origins = var.allowed_origins
    allow_methods = ["POST", "OPTIONS"]
    allow_headers = ["authorization", "content-type"]
    max_age       = 300
  }
}

resource "aws_apigatewayv2_authorizer" "runbook" {
  api_id           = aws_apigatewayv2_api.runbook.id
  name             = "CognitoAccessToken"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]
  jwt_configuration {
    audience = [var.client_id]
    issuer   = "https://cognito-idp.us-east-1.amazonaws.com/${var.user_pool_id}"
  }
}

resource "aws_apigatewayv2_integration" "runbook" {
  api_id                 = aws_apigatewayv2_api.runbook.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.runbook.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 30000
}

resource "aws_apigatewayv2_route" "runbook" {
  for_each             = toset(local.routes)
  api_id               = aws_apigatewayv2_api.runbook.id
  route_key            = "POST /runbook/${each.key}"
  target               = "integrations/${aws_apigatewayv2_integration.runbook.id}"
  authorization_type   = "JWT"
  authorizer_id        = aws_apigatewayv2_authorizer.runbook.id
  authorization_scopes = ["aws.cognito.signin.user.admin"]
}

# About 2 requests/s, burst 5.
resource "aws_apigatewayv2_stage" "runbook" {
  api_id      = aws_apigatewayv2_api.runbook.id
  name        = "$default"
  auto_deploy = true
  default_route_settings {
    throttling_burst_limit = 5
    throttling_rate_limit  = 2
  }
  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.api.arn
    format          = jsonencode({ requestId = "$context.requestId", status = "$context.status", route = "$context.routeKey", latency = "$context.responseLatency" })
  }
}

resource "aws_lambda_permission" "api" {
  statement_id  = "AllowRunbookRoutes"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.runbook.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.runbook.execution_arn}/*/POST/runbook/*"
}

output "runbook" {
  value = {
    base_url    = aws_apigatewayv2_api.runbook.api_endpoint
    routes      = [for r in local.routes : "POST /runbook/${r}"]
    region      = "us-east-1"
    user_pool   = var.user_pool_id
    client_id   = var.client_id
    usage_table = aws_dynamodb_table.usage.name
    docs_table  = aws_dynamodb_table.docs.name
  }
}
