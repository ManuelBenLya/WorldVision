# Bronze tables over the Parquet files ingestion writes to the lake bucket.
# Columns come from bronze_tables.json, generated from the ingestion code
# (`make bronze-schema`; tests/test_catalog.py fails if it is stale).
#
# The GDELT feeds hold one file per 15-minute slot under date=YYYY-MM-DD/ folders.
# Partition projection computes those folders from the query's filter on slot_date, so
# there are no partitions to register and no Glue crawler to pay for. The key is not
# called "date" because GKG has its own DATE column.
locals {
  bronze_tables     = jsondecode(file("${path.module}/bronze_tables.json"))
  bronze_root       = "s3://${module.lake.name}/bronze"
  bronze_first_date = "2025-12-01" # oldest GDELT partition in the lake

  slot_date_projection = {
    "projection.enabled"                 = "true"
    "projection.slot_date.type"          = "date"
    "projection.slot_date.format"        = "yyyy-MM-dd"
    "projection.slot_date.interval"      = "1"
    "projection.slot_date.interval.unit" = "DAYS"
    # Slot names run ahead of the clock, so tomorrow's folder can exist before midnight.
    "projection.slot_date.range" = "${local.bronze_first_date},NOW+1DAYS"
  }
}

resource "aws_glue_catalog_table" "bronze" {
  for_each = local.bronze_tables

  database_name = aws_glue_catalog_database.this["bronze"].name
  name          = each.key
  description   = each.value.description
  table_type    = "EXTERNAL_TABLE"

  parameters = merge(
    { classification = "parquet", EXTERNAL = "TRUE" },
    each.value.partitioned ? merge(local.slot_date_projection, {
      "storage.location.template" = "${local.bronze_root}/${each.key}/date=$${slot_date}/"
    }) : {},
  )

  dynamic "partition_keys" {
    for_each = each.value.partitioned ? ["slot_date"] : []
    content {
      name    = partition_keys.value
      type    = "date"
      comment = "Day of the 15-minute slot (UTC), from the date= folder"
    }
  }

  storage_descriptor {
    location      = "${local.bronze_root}/${each.key}/"
    input_format  = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat"

    ser_de_info {
      serialization_library = "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"
    }

    dynamic "columns" {
      for_each = each.value.columns
      content {
        name = columns.value.name
        type = columns.value.type
      }
    }
  }
}
