variable "name" {
  description = "Globally unique bucket name."
  type        = string
}

variable "versioning" {
  description = "Keep previous versions of overwritten or deleted objects."
  type        = bool
  default     = false
}

variable "force_destroy" {
  description = "Let terraform destroy delete the bucket even if it still holds objects."
  type        = bool
  default     = false
}

variable "lifecycle_rules" {
  description = "Expiration rules, each for one key prefix (\"\" means the whole bucket)."
  type = list(object({
    id                         = string
    prefix                     = optional(string, "")
    expiration_days            = optional(number)
    noncurrent_expiration_days = optional(number)
  }))
  default = []
}

variable "policy_documents" {
  description = "Extra bucket policy documents (JSON), merged with the HTTPS-only deny."
  type        = list(string)
  default     = []
}
