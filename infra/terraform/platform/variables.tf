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

variable "bedrock_budget_usd" {
  description = "Monthly Bedrock spend (before credits) that triggers its own budget alerts. The news chat may spend up to $1.33 a day of it (ADR-0014)."
  type        = number
  default     = 50
}

variable "monthly_budget_usd" {
  description = "Monthly spend (before credits) that triggers the budget alerts."
  type        = number
  default     = 65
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

variable "pipeline_image_tag" {
  description = "Tag of the pipeline image in ECR. `make aws-image` writes it to pipeline.auto.tfvars; until then no function is created."
  type        = string
  default     = null
}

variable "pipeline_schedules_enabled" {
  description = "Run the pipeline on its schedules. While false the functions exist but only run when invoked by hand (`make aws-run`)."
  type        = bool
  default     = false
}

variable "pipeline_images_to_keep" {
  description = "Pipeline images ECR keeps; older ones are deleted."
  type        = number
  default     = 5
}

variable "web_domain" {
  description = "Custom domain of the web app (e.g. worldvision.is-a.dev), served besides the *.cloudfront.net address. Setting it requests a certificate; the web_domain_records output lists the DNS records to publish."
  type        = string
  default     = null
}

variable "web_domain_enabled" {
  description = "Serve the web app on web_domain. Set true only once the records of web_domain_records are published: CloudFront needs an issued certificate."
  type        = bool
  default     = false

  validation {
    condition     = !var.web_domain_enabled || var.web_domain != null
    error_message = "web_domain_enabled needs web_domain."
  }
}

variable "log_retention_days" {
  description = "Days CloudWatch keeps the pipeline logs."
  type        = number
  default     = 14
}
