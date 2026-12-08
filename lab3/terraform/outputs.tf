output "api_base_url" {
  description = "Base URL of the HTTP API"
  value       = aws_apigatewayv2_api.main.api_endpoint
}

output "ingest_url" {
  description = "Sensor measurements endpoint"
  value       = "${aws_apigatewayv2_api.main.api_endpoint}/measurements"
}

output "api_key" {
  description = "Secret API key"
  value       = random_password.api_key.result
  sensitive   = true  #приховати
}

output "queue_url" {
  description = "SQS measurements queue URL"
  value       = aws_sqs_queue.measurements.url
}

output "queue_arn" {
  description = "SQS measurements queue ARN"
  value       = aws_sqs_queue.measurements.arn
}

output "ingest_function_name" {
  description = "Ingest Lambda function name"
  value       = aws_lambda_function.ingest.function_name
}