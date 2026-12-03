variable "region" {
  description = "AWS region for every WorldVision resource."
  type        = string
  default     = "eu-west-1"
}

variable "account_id" {
  description = "The AWS account WorldVision runs in. Set it in terraform.tfvars (git-ignored)."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "account_id must be the 12-digit AWS account number."
  }
}
