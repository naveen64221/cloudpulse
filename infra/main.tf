locals {
  checker_name = "${var.name}-checker"
  status_name  = "${var.name}-status"
  # Lambda env vars are strings: the target list travels as JSON.
  targets_json = jsonencode([for t in var.targets : { for k, v in t : k => v if v != null }])
}

# ---------------------------------------------------------------- code package
# Standard-library Python only (boto3 is built into the Lambda runtime), so the
# zip is just our source folder: no layers, no build step.
data "archive_file" "code" {
  type        = "zip"
  source_dir  = "${path.module}/../src"
  output_path = "${path.module}/build/lambda.zip"
  excludes    = ["**/__pycache__/**", "**/*.pyc"]
}

# ---------------------------------------------------------------- storage
# PROVISIONED 10 read / 5 write units stays inside the always-free 25 + 25.
# (On-demand mode is NOT covered by the free tier.)
resource "aws_dynamodb_table" "checks" {
  name           = var.name
  billing_mode   = "PROVISIONED"
  read_capacity  = 10
  write_capacity = 5
  hash_key       = "pk"
  range_key      = "sk"

  attribute {
    name = "pk"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }

  # Old checks delete themselves (free): 30 days for checks, 90 for incidents.
  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}

# ---------------------------------------------------------------- alerts
resource "aws_sns_topic" "alerts" {
  name = "${var.name}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# ---------------------------------------------------------------- logs
resource "aws_cloudwatch_log_group" "checker" {
  name              = "/aws/lambda/${local.checker_name}"
  retention_in_days = var.log_retention_days
}

resource "aws_cloudwatch_log_group" "status" {
  name              = "/aws/lambda/${local.status_name}"
  retention_in_days = var.log_retention_days
}

# ---------------------------------------------------------------- Lambda 1: checker
resource "aws_lambda_function" "checker" {
  function_name    = local.checker_name
  description      = "Checks every target, stores results, emails on DOWN / RECOVERED."
  role             = aws_iam_role.checker.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "cloudpulse.handler_check.handler"
  filename         = data.archive_file.code.output_path
  source_code_hash = data.archive_file.code.output_base64sha256
  memory_size      = 128
  timeout          = 60

  environment {
    variables = {
      TABLE_NAME        = aws_dynamodb_table.checks.name
      TOPIC_ARN         = aws_sns_topic.alerts.arn
      TARGETS           = local.targets_json
      FAILURE_THRESHOLD = tostring(var.failure_threshold)
      TIMEOUT_SECONDS   = "10"
      STATUS_URL        = aws_lambda_function_url.status.function_url
    }
  }

  depends_on = [aws_cloudwatch_log_group.checker, aws_iam_role_policy.checker]
}

# Scheduled EventBridge rules are free.
resource "aws_cloudwatch_event_rule" "every_5_minutes" {
  name                = "${var.name}-schedule"
  description         = "Run the CloudPulse checker."
  schedule_expression = var.schedule
}

resource "aws_cloudwatch_event_target" "checker" {
  rule = aws_cloudwatch_event_rule.every_5_minutes.name
  arn  = aws_lambda_function.checker.arn
}

resource "aws_lambda_permission" "eventbridge" {
  statement_id  = "AllowEventBridge"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.checker.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.every_5_minutes.arn
}

# ---------------------------------------------------------------- Lambda 2: status page
resource "aws_lambda_function" "status" {
  function_name    = local.status_name
  description      = "Public status page + JSON API."
  role             = aws_iam_role.status.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "cloudpulse.handler_status.handler"
  filename         = data.archive_file.code.output_path
  source_code_hash = data.archive_file.code.output_base64sha256
  memory_size      = 128
  timeout          = 10

  environment {
    variables = {
      TABLE_NAME = aws_dynamodb_table.checks.name
      TARGETS    = local.targets_json
      PAGE_TITLE = var.page_title
    }
  }

  depends_on = [aws_cloudwatch_log_group.status, aws_iam_role_policy.status]
}

# A Function URL gives the Lambda its own https:// address for free
# (no API Gateway needed).
resource "aws_lambda_function_url" "status" {
  function_name      = aws_lambda_function.status.function_name
  authorization_type = "NONE"
}

# Public URLs need two resource-policy statements (AWS rule since Oct 2025).
resource "aws_lambda_permission" "url_public" {
  statement_id           = "FunctionURLAllowPublicAccess"
  action                 = "lambda:InvokeFunctionUrl"
  function_name          = aws_lambda_function.status.function_name
  principal              = "*"
  function_url_auth_type = "NONE"
}

resource "aws_lambda_permission" "url_invoke" {
  statement_id  = "FunctionURLAllowInvokeAction"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.status.function_name
  principal     = "*"
}
