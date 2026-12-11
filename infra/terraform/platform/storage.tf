locals {
  # The account number makes bucket names globally unique without random suffixes.
  bucket_prefix = "worldvision-${var.account_id}"
}

# The lake: bronze files from ingestion, dbt tables, and the serving exports.
# No versioning: everything in it can be rebuilt from GDELT, World Bank and UCDP, and
# re-ingestion overwrites files on purpose.
module "lake" {
  source = "../modules/private-bucket"

  name          = "${local.bucket_prefix}-lake"
  force_destroy = var.lake_force_destroy

  # The web distribution reads the serving exports, and nothing else (web.tf).
  policy_documents = [data.aws_iam_policy_document.cloudfront_reads_serving.json]
}

# Athena writes every query result here; nothing in it is worth keeping for long.
module "athena_results" {
  source = "../modules/private-bucket"

  name          = "${local.bucket_prefix}-athena-results"
  force_destroy = true

  lifecycle_rules = [
    { id = "expire-query-results", expiration_days = var.athena_results_retention_days },
  ]
}
