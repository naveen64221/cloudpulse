output "status_page_url" {
  description = "Open this in your browser."
  value       = aws_lambda_function_url.status.function_url
}

output "github_deploy_role_arn" {
  description = "Put this in the GitHub repo variable AWS_DEPLOY_ROLE_ARN."
  value       = aws_iam_role.github_deploy.arn
}

output "checker_function" {
  value = aws_lambda_function.checker.function_name
}

output "status_function" {
  value = aws_lambda_function.status.function_name
}

output "table" {
  value = aws_dynamodb_table.checks.name
}

output "next_step" {
  value = "Check ${var.alert_email} for an email from AWS Notifications and click 'Confirm subscription', or you will get no alerts."
}
