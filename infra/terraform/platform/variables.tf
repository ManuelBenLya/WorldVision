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

variable "alert_email" {
  description = "Where budget and pipeline alerts go. Set it in terraform.tfvars (git-ignored)."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[^@[:space:]]+@[^@[:space:]]+\\.[^@[:space:]]+$", var.alert_email))
    error_message = "alert_email must be an email address."
  }
}

variable "monthly_budget_usd" {
  description = "Monthly spend (before credits) that triggers the budget alerts."
  type        = number
  default     = 5
}

variable "athena_bytes_scanned_cutoff_gb" {
  description = "Athena cancels any query that would scan more than this (in GiB). 5 GiB costs at most $0.025."
  type        = number
  default     = 5
}

variable "athena_results_retention_days" {
  description = "Days Athena query results are kept before S3 deletes them."
  type        = number
  default     = 7
}

variable "lake_force_destroy" {
  description = "Let terraform destroy delete the lake bucket with its data. Set true only to tear everything down."
  type        = bool
  default     = false
}
