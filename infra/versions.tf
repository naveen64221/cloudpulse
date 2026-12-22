terraform {
  required_version = ">= 1.9"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
  }

  # State stays on your laptop (terraform.tfstate, gitignored). That keeps the
  # project at $0: no S3 bucket. GitHub Actions only updates Lambda code, it
  # never runs Terraform, so it does not need the state. See README.
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = "cloudpulse"
      ManagedBy = "terraform"
      Repo      = "github.com/${var.github_repo}"
    }
  }
}
