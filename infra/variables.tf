variable "region" {
  description = "AWS region for everything."
  type        = string
  default     = "us-east-1"
}

variable "name" {
  description = "Prefix for every resource name."
  type        = string
  default     = "cloudpulse"
}

variable "alert_email" {
  description = "Where DOWN / RECOVERED emails go. AWS sends a confirmation email first: click the link in it."
  type        = string
}

variable "targets" {
  description = "Websites to check. `expect` is optional text that must appear on the page."

  type = list(object({
    name   = string
    url    = string
    expect = optional(string)
  }))

  validation {
    condition     = length(var.targets) > 0 && length(var.targets) <= 20
    error_message = "Give between 1 and 20 targets."
  }
  validation {
    condition     = alltrue([for t in var.targets : can(regex("^https?://", t.url))])
    error_message = "Every target url must start with http:// or https://."
  }
  validation {
    condition     = length(distinct([for t in var.targets : t.name])) == length(var.targets)
    error_message = "Target names must be unique."
  }
}

variable "schedule" {
  description = "How often to check. EventBridge rate expression."
  type        = string
  default     = "rate(5 minutes)"
}

variable "failure_threshold" {
  description = "Failed checks in a row before a site counts as DOWN (avoids alerts on one-off blips)."
  type        = number
  default     = 2
}

variable "page_title" {
  type    = string
  default = "CloudPulse status"
}

variable "log_retention_days" {
  description = "Keep Lambda logs this long (short = stays inside the free 5 GB)."
  type        = number
  default     = 7
}

variable "github_repo" {
  description = "owner/repo allowed to deploy Lambda code through GitHub OIDC."
  type        = string
  default     = "naveen64221/cloudpulse"
}

variable "create_github_oidc_provider" {
  description = "Set to false if this AWS account already has the token.actions.githubusercontent.com OIDC provider."
  type        = bool
  default     = true
}

variable "github_owner_id" {
  description = "Numeric GitHub user ID. Repos created after July 2026 use ID-based OIDC subjects."
  type        = string
  default     = ""
}

variable "github_repo_id" {
  description = "Numeric GitHub repository ID."
  type        = string
  default     = ""
}
