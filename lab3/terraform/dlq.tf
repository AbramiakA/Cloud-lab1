resource "aws_sqs_queue" "dlq" {
  name                      = "${var.project_name}-dlq"
  message_retention_seconds = 1209600   #14 днів
  sqs_managed_sse_enabled   = true
}

output "dlq_url" {
  value = aws_sqs_queue.dlq.url
}