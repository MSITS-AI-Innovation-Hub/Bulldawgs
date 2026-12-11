resource "aws_dynamodb_table" "chat_history" {
  name                        = "${local.name}-chat-history"
  billing_mode                = "PAY_PER_REQUEST"
  hash_key                    = "pk"
  range_key                   = "sk"
  deletion_protection_enabled = true

  attribute {
    name = "pk"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }
  attribute {
    name = "recent"
    type = "S"
  }

  global_secondary_index {
    name            = "recent"
    hash_key        = "pk"
    range_key       = "recent"
    projection_type = "ALL"
  }

  point_in_time_recovery {
    enabled = true
  }
}

resource "aws_apigatewayv2_route" "chat_history" {
  for_each = toset(["list", "create", "get", "turn", "delete"])

  api_id               = aws_apigatewayv2_api.chat.id
  route_key            = "POST /chat/history/${each.key}"
  target               = "integrations/${aws_apigatewayv2_integration.chat.id}"
  authorization_type   = "JWT"
  authorizer_id        = aws_apigatewayv2_authorizer.chat.id
  authorization_scopes = ["aws.cognito.signin.user.admin"]
}

resource "aws_lambda_permission" "chat_history" {
  statement_id  = "AllowChatHistoryRoutes"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.chat.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.chat.execution_arn}/*/POST/chat/history/*"
}
