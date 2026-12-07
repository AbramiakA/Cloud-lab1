# API key

resource "random_password" "api_key" {
  length  = 40
  special = false
}


# SQS queue

resource "aws_sqs_queue" "measurements" {
  name                       = "${var.project_name}-measurements"
  visibility_timeout_seconds = 180
  message_retention_seconds  = 86400
  receive_wait_time_seconds  = 20
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3
  })
}


# Lambda deployment package

data "archive_file" "ingest" {
  type        = "zip"
  source_file = "${path.module}/../functions/ingest/handler.py"
  output_path = "${path.module}/ingest.zip"
}


# CloudWatch logs

resource "aws_cloudwatch_log_group" "ingest" {
  name              = "/aws/lambda/${var.project_name}-ingest"
  retention_in_days = 7
}


# Lambda execution role

resource "aws_iam_role" "ingest" {
  name = "${var.project_name}-ingest-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Effect = "Allow"

        Principal = {
          Service = "lambda.amazonaws.com"
        }

        Action = "sts:AssumeRole"
      }
    ]
  })
}


# Lambda permissions

resource "aws_iam_role_policy" "ingest" {
  name = "${var.project_name}-ingest-policy"
  role = aws_iam_role.ingest.id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Effect = "Allow"

        Action = [
          "sqs:SendMessage"
        ]

        Resource = aws_sqs_queue.measurements.arn
      },
      {
        Effect = "Allow"

        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]

        Resource = "${aws_cloudwatch_log_group.ingest.arn}:*"
      }
    ]
  })
}


# Ingest Lambda function

resource "aws_lambda_function" "ingest" {
  function_name = "${var.project_name}-ingest"

  role    = aws_iam_role.ingest.arn
  runtime = "python3.12"
  handler = "handler.lambda_handler"

  filename         = data.archive_file.ingest.output_path
  source_code_hash = data.archive_file.ingest.output_base64sha256

  memory_size = 128
  timeout     = 10

  environment {
    variables = {
      QUEUE_URL     = aws_sqs_queue.measurements.url
      CAMERA_BUCKET = aws_s3_bucket.camera.bucket
      API_KEY       = random_password.api_key.result
    }
  }

  depends_on = [
    aws_iam_role_policy.ingest,
    aws_cloudwatch_log_group.ingest
  ]
}


# HTTP API Gateway

resource "aws_apigatewayv2_api" "main" {
  name          = "${var.project_name}-api"
  protocol_type = "HTTP"
}


# API Gateway integration

resource "aws_apigatewayv2_integration" "ingest" {
  api_id = aws_apigatewayv2_api.main.id

  integration_type       = "AWS_PROXY"
  integration_method     = "POST"
  integration_uri        = aws_lambda_function.ingest.invoke_arn
  payload_format_version = "2.0"
}


# POST /measurements route

resource "aws_apigatewayv2_route" "ingest" {
  api_id    = aws_apigatewayv2_api.main.id
  route_key = "POST /measurements"

  target = "integrations/${aws_apigatewayv2_integration.ingest.id}"
}


# API Gateway stage

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.main.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_burst_limit = 200
    throttling_rate_limit  = 100
  }
}


# Allow API Gateway to invoke Lambda

resource "aws_lambda_permission" "api_gateway" {
  statement_id  = "AllowAPIGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.ingest.function_name
  principal     = "apigateway.amazonaws.com"

  source_arn = "${aws_apigatewayv2_api.main.execution_arn}/*/POST/measurements"
}