# Creates the bucket that holds the Terraform state of every other stack. It keeps its own
# state locally (bootstrap/terraform.tfstate, git-ignored): a stack cannot store its state
# in a bucket it has not created yet. Run it once with `make tf-bootstrap`.

terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = var.region

  # Refuse to run with credentials from any other account.
  allowed_account_ids = [var.account_id]

  default_tags {
    tags = {
      project    = "worldvision"
      stack      = "bootstrap"
      managed_by = "terraform"
    }
  }
}

module "state_bucket" {
  source = "../modules/private-bucket"

  name       = "worldvision-${var.account_id}-tfstate"
  versioning = true

  # Old versions let a broken state be rolled back; three months of them is plenty.
  lifecycle_rules = [
    { id = "expire-old-state-versions", noncurrent_expiration_days = 90 },
  ]
}
