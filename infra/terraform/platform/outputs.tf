output "lake_bucket" {
  description = "Bucket for the lake (bronze files, dbt tables, serving exports)."
  value       = module.lake.name
}

output "athena_results_bucket" {
  description = "Bucket where Athena writes query results."
  value       = module.athena_results.name
}

output "athena_workgroup" {
  description = "Athena workgroup for dbt and ad hoc queries."
  value       = aws_athena_workgroup.this.name
}

output "glue_databases" {
  description = "Glue databases (the Athena equivalent of DuckDB schemas)."
  value       = sort(keys(aws_glue_catalog_database.this))
}

output "bronze_tables" {
  description = "Glue tables over the bronze files in the lake bucket."
  value       = sort(keys(aws_glue_catalog_table.bronze))
}

output "alerts_topic_arn" {
  description = "SNS topic that pipeline alarms publish to."
  value       = aws_sns_topic.alerts.arn
}

output "pipeline_repository_url" {
  description = "ECR repository for the pipeline image (`make aws-image` pushes to it)."
  value       = aws_ecr_repository.pipeline.repository_url
}

output "pipeline_registry" {
  description = "ECR registry host, for docker login."
  value       = split("/", aws_ecr_repository.pipeline.repository_url)[0]
}

output "pipeline_functions" {
  description = "Lambda functions of the pipeline, by handler."
  value       = { for key, fn in aws_lambda_function.pipeline : key => fn.function_name }
}

output "web_url" {
  description = "Public address of the web app (CloudFront)."
  value       = "https://${var.web_domain_enabled ? var.web_domain : aws_cloudfront_distribution.web.domain_name}"
}

output "web_domain_records" {
  description = "DNS records web_domain needs: a CNAME to CloudFront and the certificate's validation record."
  value = var.web_domain == null ? null : concat(
    [{ name = var.web_domain, type = "CNAME", value = aws_cloudfront_distribution.web.domain_name }],
    [for option in aws_acm_certificate.web[0].domain_validation_options : {
      name  = trimsuffix(option.resource_record_name, ".")
      type  = option.resource_record_type
      value = trimsuffix(option.resource_record_value, ".")
    }],
  )
}

output "web_bucket" {
  description = "Bucket that holds the web app build (`make web-deploy` uploads to it)."
  value       = module.web.name
}

output "web_distribution_id" {
  description = "CloudFront distribution of the web app."
  value       = aws_cloudfront_distribution.web.id
}
