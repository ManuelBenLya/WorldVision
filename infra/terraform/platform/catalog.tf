# Glue databases play the role of DuckDB schemas, with the same names that
# transform/macros/generate_schema_name.sql produces, so the dbt models need no changes.
# Bronze tables are declared here in a later milestone, not discovered by Glue crawlers
# (billed per DPU-hour).
locals {
  glue_databases = {
    bronze       = "Source files as ingested (GDELT, World Bank, UCDP), every column a string"
    reference    = "dbt seeds: countries, CAMEO codes and code mappings"
    staging      = "dbt staging models: typed and renamed sources"
    intermediate = "dbt intermediate models"
    marts        = "dbt marts read by the serving export and the app"
  }
}

resource "aws_glue_catalog_database" "this" {
  for_each = local.glue_databases

  name        = each.key
  description = each.value
}
