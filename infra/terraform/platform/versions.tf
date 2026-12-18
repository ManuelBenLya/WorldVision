terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # State in the bootstrap bucket, locked with an S3 lock file (no DynamoDB table).
  # bucket and region come from backend.hcl (git-ignored), written by `make tf-init`.
  backend "s3" {
    key          = "platform/terraform.tfstate"
    use_lockfile = true
    encrypt      = true
  }
}

provider "aws" {
  region = var.region

  # Refuse to run with credentials from any other account.
  allowed_account_ids = [var.account_id]

  default_tags {
    tags = {
      project    = "worldvision"
      stack      = "platform"
      managed_by = "terraform"
    }
  }
}
