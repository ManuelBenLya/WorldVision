output "state_bucket" {
  description = "Bucket holding the Terraform state of the other stacks."
  value       = module.state_bucket.name
}

output "backend_config" {
  description = "Backend settings for the platform stack; `make tf-init` writes them to platform/backend.hcl."
  value       = <<-EOT
    bucket = "${module.state_bucket.name}"
    region = "${var.region}"
  EOT
}
