resource "aws_bedrock_guardrail" "chat" {
  name                      = "${local.name}-chat"
  description               = "development input safety and grounded-answer checks"
  blocked_input_messaging   = "This request cannot be processed. Ask a procedural question without personal case information."
  blocked_outputs_messaging = "A supported answer could not be safely produced. Please consult the cited source or an agency reviewer."

  content_policy_config {
    # MEDIUM: HIGH also blocked low-confidence hits on plain procedural text.
    dynamic "filters_config" {
      for_each = {
        HATE          = "HIGH"
        INSULTS       = "MEDIUM"
        SEXUAL        = "HIGH"
        VIOLENCE      = "LOW"
        MISCONDUCT    = "MEDIUM"
        PROMPT_ATTACK = "MEDIUM"
      }
      content {
        type            = filters_config.key
        input_strength  = filters_config.value
        output_strength = filters_config.key == "PROMPT_ATTACK" ? "NONE" : filters_config.value
      }
    }
  }
  sensitive_information_policy_config {
    dynamic "pii_entities_config" {
      for_each = toset(["US_SOCIAL_SECURITY_NUMBER", "CREDIT_DEBIT_CARD_NUMBER"])
      content {
        type   = pii_entities_config.value
        action = "BLOCK"
      }
    }
  }
  contextual_grounding_policy_config {
    filters_config {
      type      = "GROUNDING"
      threshold = 0.7
    }
    filters_config {
      type      = "RELEVANCE"
      threshold = 0.7
    }
  }
}

resource "aws_bedrock_guardrail_version" "chat" {
  guardrail_arn = aws_bedrock_guardrail.chat.guardrail_arn
  description   = "Pinned development chat policy"
  skip_destroy  = true
  lifecycle {
    replace_triggered_by = [aws_bedrock_guardrail.chat]
  }
}

output "chat_guardrail" {
  value = {
    id      = aws_bedrock_guardrail.chat.guardrail_id
    arn     = aws_bedrock_guardrail.chat.guardrail_arn
    version = aws_bedrock_guardrail_version.chat.version
  }
}
