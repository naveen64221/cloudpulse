# GitHub Actions deploys new Lambda code WITHOUT any stored AWS keys:
# GitHub signs a short-lived token (OIDC), AWS checks it came from this repo's
# main branch, and hands out 1-hour credentials for this one role.

resource "aws_iam_openid_connect_provider" "github" {
  count          = var.create_github_oidc_provider ? 1 : 0
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_oidc_provider ? 0 : 1
  url   = "https://token.actions.githubusercontent.com"
}

locals {
  github_oidc_arn = var.create_github_oidc_provider ? aws_iam_openid_connect_provider.github[0].arn : data.aws_iam_openid_connect_provider.github[0].arn
}

data "aws_iam_policy_document" "github_assume" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [local.github_oidc_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    # Only the main branch of this one repo. Pull requests and forks get nothing.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [local.github_subject]
    }
  }
}

resource "aws_iam_role" "github_deploy" {
  name                 = "${var.name}-github-deploy"
  assume_role_policy   = data.aws_iam_policy_document.github_assume.json
  max_session_duration = 3600
}

# The deploy role can update the code of our 2 functions and run the checker
# once as a smoke test. It cannot read data, change IAM, or touch anything else.
data "aws_iam_policy_document" "github_deploy" {
  statement {
    sid       = "UpdateCode"
    actions   = ["lambda:UpdateFunctionCode", "lambda:GetFunction", "lambda:GetFunctionConfiguration"]
    resources = [aws_lambda_function.checker.arn, aws_lambda_function.status.arn]
  }
  statement {
    sid       = "SmokeTest"
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.checker.arn]
  }
}

resource "aws_iam_role_policy" "github_deploy" {
  name   = "deploy-lambda-code"
  role   = aws_iam_role.github_deploy.id
  policy = data.aws_iam_policy_document.github_deploy.json
}

# Repos created after July 2026 send an immutable OIDC subject with numeric
# owner and repo IDs. When the IDs are set, trust ONLY that exact form.
locals {
  use_ids        = var.github_owner_id != "" && var.github_repo_id != ""
  github_subject = local.use_ids ? "repo:${split("/", var.github_repo)[0]}@${var.github_owner_id}/${split("/", var.github_repo)[1]}@${var.github_repo_id}:ref:refs/heads/main" : "repo:${var.github_repo}:ref:refs/heads/main"
}
