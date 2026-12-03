# Every WorldVision query runs in this workgroup. Its settings are enforced, so a client
# cannot send results elsewhere or bypass the scan limit, the main cost guardrail
# ($5 per TB scanned).
resource "aws_athena_workgroup" "this" {
  name          = "worldvision"
  description   = "dbt runs, serving exports and ad hoc queries"
  force_destroy = true

  configuration {
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = true
    bytes_scanned_cutoff_per_query     = var.athena_bytes_scanned_cutoff_gb * 1024 * 1024 * 1024

    engine_version {
      selected_engine_version = "Athena engine version 3"
    }

    result_configuration {
      output_location = "s3://${module.athena_results.name}/"

      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }
}
