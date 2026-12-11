variable "generation_enabled" {
  description = "Enable only after an authorized Sonnet smoke test succeeds."
  type        = bool
  default     = false
}

variable "permissions_boundary_name" {
  description = "Name of an IAM permissions boundary policy required by the sandbox account, if any."
  type        = string
  default     = ""
}

variable "chat_allowed_origins" {
  type    = list(string)
  default = ["http://localhost:5173", "http://localhost:3000"]
}

locals {
  chat_function_name = "${local.name}-chat"
  chat_log_name      = "/aws/lambda/${local.chat_function_name}"
  api_log_name       = "/aws/apigateway/${local.name}-chat"
  chat_log_arn       = "arn:aws:logs:us-east-1:${data.aws_caller_identity.current.account_id}:log-group:${local.chat_log_name}"
  api_log_arn        = "arn:aws:logs:us-east-1:${data.aws_caller_identity.current.account_id}:log-group:${local.api_log_name}"
  model_id           = "us.anthropic.claude-sonnet-4-6"
}

resource "aws_cognito_user_pool" "chat" {
  name                = "${local.name}-chat"
  deletion_protection = "ACTIVE"
  mfa_configuration   = "OFF" # Development only; review before production.
  admin_create_user_config { allow_admin_create_user_only = true }
  account_recovery_setting {
    recovery_mechanism {
      name     = "admin_only"
      priority = 1
    }
  }
  password_policy {
    minimum_length                   = 14
    require_lowercase                = true
    require_numbers                  = true
    require_symbols                  = true
    require_uppercase                = true
    temporary_password_validity_days = 1
  }
}

resource "aws_cognito_user_pool_client" "chat" {
  name                          = "${local.name}-browser"
  user_pool_id                  = aws_cognito_user_pool.chat.id
  generate_secret               = false
  explicit_auth_flows           = ["ALLOW_USER_SRP_AUTH", "ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true
  access_token_validity         = 15
  id_token_validity             = 15
  refresh_token_validity        = 1
  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }
}

resource "aws_cloudwatch_log_group" "chat" {
  name              = local.chat_log_name
  retention_in_days = 7
  kms_key_id        = aws_kms_key.ingestion_logs.arn
}

resource "aws_cloudwatch_log_group" "chat_api" {
  name              = local.api_log_name
  retention_in_days = 7
  kms_key_id        = aws_kms_key.ingestion_logs.arn
}

resource "aws_iam_role" "chat" {
  name                 = "PIDevelopmentChat"
  permissions_boundary = var.permissions_boundary_name == "" ? null : "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/${var.permissions_boundary_name}"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy" "chat" {
  name = "PIChatSelectedEvidence"
  role = aws_iam_role.chat.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.chat.arn}:*" },
      { Effect = "Allow", Action = ["bedrock:Retrieve"], Resource = aws_bedrockagent_knowledge_base.development.arn },
      { Effect = "Allow", Action = ["bedrock:ApplyGuardrail"], Resource = aws_bedrock_guardrail.chat.guardrail_arn },
      { Effect = "Allow", Action = ["s3:GetObject"], Resource = ["${local.bucket_arn}/retrieval/dev/manual/*", "${local.bucket_arn}/retrieval/dev/authority/*.md"] },
      { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:ConditionCheckItem", "dynamodb:BatchWriteItem", "dynamodb:Query"], Resource = [aws_dynamodb_table.chat_history.arn, "${aws_dynamodb_table.chat_history.arn}/index/recent"] },
      { Effect = "Allow", Action = ["bedrock:InvokeModel"], Resource = "arn:aws:bedrock:us-east-1:${data.aws_caller_identity.current.account_id}:inference-profile/${local.model_id}" },
      {
        Effect    = "Allow", Action = ["bedrock:InvokeModel"]
        Resource  = [for region in ["us-east-1", "us-east-2", "us-west-2"] : "arn:aws:bedrock:${region}::foundation-model/anthropic.claude-sonnet-4-6"]
        Condition = { StringEquals = { "bedrock:InferenceProfileArn" = "arn:aws:bedrock:us-east-1:${data.aws_caller_identity.current.account_id}:inference-profile/${local.model_id}" } }
      }
    ]
  })
}

resource "aws_lambda_function" "chat" {
  function_name    = local.chat_function_name
  role             = aws_iam_role.chat.arn
  handler          = "chat_service.handler.handler"
  runtime          = "python3.12"
  filename         = "${path.module}/../../content/build/chat.zip"
  source_code_hash = fileexists("${path.module}/../../content/build/chat.zip") ? filebase64sha256("${path.module}/../../content/build/chat.zip") : null
  lifecycle {
    precondition {
      condition     = fileexists("${path.module}/../../content/build/chat.zip")
      error_message = "Build the Lambda ZIP first: python scripts/build_chat.py from the repository root."
    }
  }
  memory_size = 256
  timeout     = 29
  environment {
    variables = {
      CONTENT_BUCKET     = data.aws_s3_bucket.content.id
      KNOWLEDGE_BASE_ID  = aws_bedrockagent_knowledge_base.development.id
      GUARDRAIL_ID       = aws_bedrock_guardrail.chat.guardrail_id
      GUARDRAIL_VERSION  = aws_bedrock_guardrail_version.chat.version
      MODEL_ID           = local.model_id
      GENERATION_ENABLED = tostring(var.generation_enabled)
      COGNITO_CLIENT_ID  = aws_cognito_user_pool_client.chat.id
      CHAT_HISTORY_TABLE = aws_dynamodb_table.chat_history.name
    }
  }
  depends_on = [aws_iam_role_policy.chat, aws_cloudwatch_log_group.chat]
}

resource "aws_apigatewayv2_api" "chat" {
  name          = "${local.name}-chat"
  protocol_type = "HTTP"
  cors_configuration {
    allow_origins = var.chat_allowed_origins
    allow_methods = ["POST", "OPTIONS"]
    allow_headers = ["authorization", "content-type"]
    max_age       = 300
  }
}

resource "aws_apigatewayv2_authorizer" "chat" {
  api_id           = aws_apigatewayv2_api.chat.id
  name             = "CognitoAccessToken"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]
  jwt_configuration {
    audience = [aws_cognito_user_pool_client.chat.id]
    issuer   = "https://cognito-idp.us-east-1.amazonaws.com/${aws_cognito_user_pool.chat.id}"
  }
}

resource "aws_apigatewayv2_integration" "chat" {
  api_id                 = aws_apigatewayv2_api.chat.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.chat.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 30000
}

resource "aws_apigatewayv2_route" "chat" {
  api_id               = aws_apigatewayv2_api.chat.id
  route_key            = "POST /chat"
  target               = "integrations/${aws_apigatewayv2_integration.chat.id}"
  authorization_type   = "JWT"
  authorizer_id        = aws_apigatewayv2_authorizer.chat.id
  authorization_scopes = ["aws.cognito.signin.user.admin"]
}

resource "aws_apigatewayv2_stage" "chat" {
  api_id      = aws_apigatewayv2_api.chat.id
  name        = "$default"
  auto_deploy = true
  default_route_settings {
    throttling_burst_limit = 5
    throttling_rate_limit  = 2
  }
  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.chat_api.arn
    format          = jsonencode({ requestId = "$context.requestId", status = "$context.status", route = "$context.routeKey", latency = "$context.responseLatency" })
  }
}

resource "aws_lambda_permission" "chat" {
  statement_id  = "AllowChatRoute"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.chat.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.chat.execution_arn}/*/POST/chat"
}

output "chat" {
  value = {
    endpoint           = "${aws_apigatewayv2_api.chat.api_endpoint}/chat"
    region             = "us-east-1"
    user_pool_id       = aws_cognito_user_pool.chat.id
    client_id          = aws_cognito_user_pool_client.chat.id
    generation_enabled = var.generation_enabled
    allowed_origins    = var.chat_allowed_origins
  }
}
