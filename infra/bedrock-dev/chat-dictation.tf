resource "aws_iam_role_policy" "chat_dictation" {
  name = "PIChatStreamingDictation"
  role = aws_iam_role.chat.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "transcribe:StartStreamTranscriptionWebSocket"
      Resource = "*"
    }]
  })
}

resource "aws_apigatewayv2_route" "chat_dictation" {
  api_id               = aws_apigatewayv2_api.chat.id
  route_key            = "POST /chat/dictation/session"
  target               = "integrations/${aws_apigatewayv2_integration.chat.id}"
  authorization_type   = "JWT"
  authorizer_id        = aws_apigatewayv2_authorizer.chat.id
  authorization_scopes = ["aws.cognito.signin.user.admin"]
}

resource "aws_lambda_permission" "chat_dictation" {
  statement_id  = "AllowChatDictationRoute"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.chat.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.chat.execution_arn}/*/POST/chat/dictation/session"
}
