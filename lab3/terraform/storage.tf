# Isolated network for the database and its Lambda clients.
data "aws_availability_zones" "storage" {
  state = "available"
}

resource "aws_vpc" "storage" {
  cidr_block           = "10.43.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "${var.project_name}-vpc" }
}

resource "aws_subnet" "storage" {
  count                   = 2
  vpc_id                  = aws_vpc.storage.id
  cidr_block              = cidrsubnet(aws_vpc.storage.cidr_block, 8, count.index)
  availability_zone       = data.aws_availability_zones.storage.names[count.index]
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.project_name}-private-${count.index + 1}" }
}

resource "aws_security_group" "storage_lambda" {
  name        = "${var.project_name}-storage-lambda"
  description = "Network access for processor and history Lambda"
  vpc_id      = aws_vpc.storage.id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "storage_db" {
  name        = "${var.project_name}-mysql"
  description = "MySQL access only from storage Lambda"
  vpc_id      = aws_vpc.storage.id

  ingress {
    from_port       = 3306
    to_port         = 3306
    protocol        = "tcp"
    security_groups = [aws_security_group.storage_lambda.id]
  }
}

resource "aws_db_subnet_group" "storage" {
  name       = "${var.project_name}-db-subnets"
  subnet_ids = aws_subnet.storage[*].id
}

resource "random_password" "storage_db" {
  length  = 32
  special = false
}

resource "aws_db_instance" "storage" {
  identifier                   = "${var.project_name}-mysql"
  engine                       = "mysql"
  engine_version               = "8.4"
  engine_lifecycle_support     = "open-source-rds-extended-support-disabled"
  instance_class               = "db.t4g.micro"
  allocated_storage            = 20
  storage_type                 = "gp2"
  storage_encrypted            = true
  db_name                      = "iot"
  username                     = "iotadmin"
  password                     = random_password.storage_db.result
  db_subnet_group_name         = aws_db_subnet_group.storage.name
  vpc_security_group_ids       = [aws_security_group.storage_db.id]
  publicly_accessible          = false
  multi_az                     = false
  auto_minor_version_upgrade   = true
  backup_retention_period      = 0
  skip_final_snapshot          = true
  delete_automated_backups     = true
  deletion_protection          = false
  performance_insights_enabled = false
  monitoring_interval          = 0
}

# One deployment package, two different Lambda handlers.
data "archive_file" "storage" {
  type        = "zip"
  source_dir  = "${path.module}/build/storage"
  output_path = "${path.module}/storage.zip"
}

locals {
  storage_functions = toset(["processor", "history"])
  storage_env = {
    RAW_TABLE     = aws_dynamodb_table.raw.name
    CAMERA_BUCKET = aws_s3_bucket.camera.bucket
    DB_HOST       = aws_db_instance.storage.address
    DB_NAME       = aws_db_instance.storage.db_name
    DB_USER       = aws_db_instance.storage.username
    DB_PASSWORD   = random_password.storage_db.result
  }
}

resource "aws_cloudwatch_log_group" "storage" {
  for_each          = local.storage_functions
  name              = "/aws/lambda/${var.project_name}-${each.key}"
  retention_in_days = 7
}

resource "aws_iam_role" "storage" {
  for_each = local.storage_functions
  name     = "${var.project_name}-${each.key}-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "storage" {
  for_each = local.storage_functions
  name     = "${var.project_name}-${each.key}-policy"
  role     = aws_iam_role.storage[each.key].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.storage[each.key].arn}:*"
      },
      {
        Effect = "Allow"
        Action = [
          "ec2:CreateNetworkInterface", "ec2:DescribeNetworkInterfaces",
          "ec2:DescribeSubnets", "ec2:DeleteNetworkInterface",
          "ec2:AssignPrivateIpAddresses", "ec2:UnassignPrivateIpAddresses"
        ]
        Resource = "*"
      }
      ], each.key == "processor" ? [
      {
        Effect   = "Allow"
        Action   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
        Resource = aws_sqs_queue.measurements.arn
      }
    ] : [])
  })
}

resource "aws_lambda_function" "storage" {
  for_each         = local.storage_functions
  function_name    = "${var.project_name}-${each.key}"
  role             = aws_iam_role.storage[each.key].arn
  runtime          = "python3.12"
  handler          = "${each.key}.lambda_handler"
  filename         = data.archive_file.storage.output_path
  source_code_hash = data.archive_file.storage.output_base64sha256
  memory_size      = 256
  timeout          = 20

  environment {
    variables = merge(local.storage_env, each.key == "history" ? {
      API_KEY = random_password.api_key.result
    } : {})
  }

  vpc_config {
    subnet_ids         = aws_subnet.storage[*].id
    security_group_ids = [aws_security_group.storage_lambda.id]
  }

  depends_on = [aws_iam_role_policy.storage, aws_cloudwatch_log_group.storage, aws_iam_role_policy.raw_processor, aws_iam_role_policy.raw_history, aws_vpc_endpoint.dynamodb]
}

resource "aws_lambda_event_source_mapping" "processor" {
  event_source_arn                   = aws_sqs_queue.measurements.arn
  function_name                      = aws_lambda_function.storage["processor"].arn
  batch_size                         = 10
  maximum_batching_window_in_seconds = 1
  function_response_types            = ["ReportBatchItemFailures"]
  enabled                            = true

  scaling_config {
    maximum_concurrency = 2
  }
}

resource "aws_apigatewayv2_integration" "history" {
  api_id                 = aws_apigatewayv2_api.main.id
  integration_type       = "AWS_PROXY"
  integration_method     = "POST"
  integration_uri        = aws_lambda_function.storage["history"].invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "history" {
  api_id    = aws_apigatewayv2_api.main.id
  route_key = "GET /sensors/{sensor_id}/history"
  target    = "integrations/${aws_apigatewayv2_integration.history.id}"
}

resource "aws_lambda_permission" "history" {
  statement_id  = "AllowAPIGatewayHistory"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.storage["history"].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.main.execution_arn}/*/GET/sensors/*/history"
}

output "history_url_template" {
  value = "${aws_apigatewayv2_api.main.api_endpoint}/sensors/{sensor_id}/history"
}

output "processor_function_name" {
  value = aws_lambda_function.storage["processor"].function_name
}

output "database_identifier" {
  value = aws_db_instance.storage.identifier
}
