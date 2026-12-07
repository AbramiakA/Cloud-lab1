data "aws_caller_identity" "bonus" {}

resource "aws_dynamodb_table" "raw" {
  name         = "${var.project_name}-raw"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "sensor_id"
  range_key    = "measured_at"

  attribute {
    name = "sensor_id"
    type = "S"
  }
  attribute {
    name = "measured_at"
    type = "S"
  }
}

resource "aws_vpc_endpoint" "dynamodb" {
  vpc_id            = aws_vpc.storage.id
  service_name      = "com.amazonaws.${var.aws_region}.dynamodb"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_vpc.storage.main_route_table_id]
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = "*"
      Action    = ["dynamodb:PutItem", "dynamodb:Query"]
      Resource  = aws_dynamodb_table.raw.arn
    }]
  })
}

resource "aws_s3_bucket" "camera" {
  bucket        = "${var.project_name}-camera-${data.aws_caller_identity.bonus.account_id}-${var.aws_region}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "camera" {
  bucket                  = aws_s3_bucket.camera.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_iam_role_policy" "raw_processor" {
  name = "${var.project_name}-raw-write"
  role = aws_iam_role.storage["processor"].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "dynamodb:PutItem"
      Resource = aws_dynamodb_table.raw.arn
    }]
  })
}

resource "aws_iam_role_policy" "raw_history" {
  name = "${var.project_name}-raw-read"
  role = aws_iam_role.storage["history"].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = "dynamodb:Query", Resource = aws_dynamodb_table.raw.arn },
      { Effect = "Allow", Action = "s3:GetObject", Resource = "${aws_s3_bucket.camera.arn}/camera/*" }
    ]
  })
}

resource "aws_iam_role_policy" "camera_ingest" {
  name = "${var.project_name}-camera-upload"
  role = aws_iam_role.ingest.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["s3:PutObject", "s3:GetObject"]
      Resource = "${aws_s3_bucket.camera.arn}/camera/*"
    }]
  })
}

resource "aws_apigatewayv2_route" "camera_upload" {
  api_id     = aws_apigatewayv2_api.main.id
  route_key  = "POST /camera/upload"
  target     = "integrations/${aws_apigatewayv2_integration.ingest.id}"
  depends_on = [aws_iam_role_policy.camera_ingest, aws_s3_bucket_public_access_block.camera]
}

resource "aws_lambda_permission" "camera_upload" {
  statement_id  = "AllowAPIGatewayCameraUpload"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.ingest.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.main.execution_arn}/*/POST/camera/upload"
}

output "raw_table_name" {
  value = aws_dynamodb_table.raw.name
}
output "camera_bucket_name" {
  value = aws_s3_bucket.camera.bucket
}
output "camera_upload_url" {
  value = "${aws_apigatewayv2_api.main.api_endpoint}/camera/upload"
}
