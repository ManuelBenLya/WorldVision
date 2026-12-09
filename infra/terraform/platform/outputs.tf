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
