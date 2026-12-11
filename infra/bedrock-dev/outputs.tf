output "knowledge_base_id" {
  value = aws_bedrockagent_knowledge_base.development.id
}
output "knowledge_base_arn" {
  value = aws_bedrockagent_knowledge_base.development.arn
}
output "data_source_ids" {
  value = { for key, source in aws_bedrockagent_data_source.development : key => source.data_source_id }
}
output "source_prefixes" {
  value = { for key, source in local.sources : key => "s3://${data.aws_s3_bucket.content.id}/${source.prefix}" }
}
output "service_role_arn" {
  value = aws_iam_role.knowledge_base.arn
}
