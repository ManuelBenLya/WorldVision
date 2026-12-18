# One role per function, each allowed only what its handler does (ADR-0006), plus the
# role EventBridge Scheduler uses to invoke them.

locals {
  arn_prefix = {
    glue   = "arn:aws:glue:${var.region}:${var.account_id}"
    athena = "arn:aws:athena:${var.region}:${var.account_id}"
  }
  # The Glue databases dbt writes to; it only reads bronze.
  dbt_databases = ["reference", "staging", "intermediate", "marts"]

  # Bronze prefixes each function writes: the sources, and what the transformation asks
  # Bedrock for: the headline labels (ADR-0011) and the story groups (ADR-0012).
  bronze_writes = {
    ingest       = ["bronze/gdelt_events/", "bronze/gdelt_gkg/"]
    slow_sources = ["bronze/worldbank_indicators/", "bronze/ucdp_ged/", "bronze/geonames_cities/"]
    transform    = ["bronze/headline_labels/", "bronze/story_groups/"]
  }

  # The only models the transformation may call: the headline labels
  # (enrichment/headlines.py) and the headline vectors (enrichment/story_groups.py).
  bedrock_model_arns = [
    "arn:aws:bedrock:${var.region}::foundation-model/openai.gpt-oss-120b-1:0",
    "arn:aws:bedrock:${var.region}::foundation-model/amazon.titan-embed-text-v2:0",
  ]
}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "pipeline" {
  for_each = local.functions

  name               = local.function_names[each.key]
  description        = "Runs the ${local.function_names[each.key]} Lambda function"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy" "pipeline" {
  for_each = local.functions

  name = "pipeline"
  role = aws_iam_role.pipeline[each.key].id
  policy = {
    ingest       = data.aws_iam_policy_document.ingest.json
    transform    = data.aws_iam_policy_document.transform.json
    slow_sources = data.aws_iam_policy_document.slow_sources.json
    ask          = data.aws_iam_policy_document.ask.json
  }[each.key]
}

# Every function writes its logs and lists the lake. Listing is not limited by prefix: S3
# answers a HEAD for a missing key with 404 only to callers allowed to list the bucket,
# and the s3:prefix condition does not apply to HEAD. Without it, "file exists?" checks
# get a 403 and fail.
data "aws_iam_policy_document" "pipeline_common" {
  for_each = local.functions

  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.pipeline[each.key].arn}:*"]
  }

  statement {
    sid       = "ListLake"
    actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [module.lake.arn]
  }
}

data "aws_iam_policy_document" "ingest" {
  source_policy_documents = [data.aws_iam_policy_document.pipeline_common["ingest"].json]

  statement {
    sid       = "WriteBronze"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = [for prefix in local.bronze_writes.ingest : "${module.lake.arn}/${prefix}*"]
  }
}

data "aws_iam_policy_document" "slow_sources" {
  source_policy_documents = [data.aws_iam_policy_document.pipeline_common["slow_sources"].json]

  statement {
    sid       = "WriteBronze"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = [for prefix in local.bronze_writes.slow_sources : "${module.lake.arn}/${prefix}*"]
  }
}

data "aws_iam_policy_document" "transform" {
  source_policy_documents = [data.aws_iam_policy_document.pipeline_common["transform"].json]

  statement {
    sid = "RunQueries"
    actions = [
      "athena:StartQueryExecution",
      "athena:StopQueryExecution",
      "athena:GetQueryExecution",
      "athena:BatchGetQueryExecution",
      "athena:GetQueryResults",
      "athena:GetWorkGroup",
    ]
    resources = [aws_athena_workgroup.this.arn]
  }

  statement {
    sid       = "ReadCatalog"
    actions   = ["athena:GetDataCatalog"]
    resources = ["${local.arn_prefix.athena}:datacatalog/*"]
  }

  # Athena checks the catalog with the caller's permissions. Reads cover bronze too.
  statement {
    sid = "ReadGlue"
    actions = [
      "glue:GetDatabase",
      "glue:GetDatabases",
      "glue:GetTable",
      "glue:GetTables",
      "glue:GetPartition",
      "glue:GetPartitions",
      "glue:BatchGetPartition",
    ]
    resources = concat(
      ["${local.arn_prefix.glue}:catalog"],
      [for db in concat(["bronze", "default"], local.dbt_databases) : "${local.arn_prefix.glue}:database/${db}"],
      [for db in concat(["bronze"], local.dbt_databases) : "${local.arn_prefix.glue}:table/${db}/*"],
    )
  }

  statement {
    sid = "WriteGlue"
    actions = [
      "glue:CreateTable",
      "glue:UpdateTable",
      "glue:DeleteTable",
      "glue:BatchDeleteTable",
      "glue:GetTableVersions",
      "glue:DeleteTableVersion",
      "glue:BatchDeleteTableVersion",
      "glue:CreatePartition",
      "glue:BatchCreatePartition",
      "glue:UpdatePartition",
      "glue:DeletePartition",
      "glue:BatchDeletePartition",
    ]
    resources = concat(
      ["${local.arn_prefix.glue}:catalog"],
      [for db in local.dbt_databases : "${local.arn_prefix.glue}:database/${db}"],
      [for db in local.dbt_databases : "${local.arn_prefix.glue}:table/${db}/*"],
    )
  }

  statement {
    sid       = "ReadBronze"
    actions   = ["s3:GetObject"]
    resources = ["${module.lake.arn}/bronze/*"]
  }

  statement {
    sid       = "WriteEnrichment"
    actions   = ["s3:PutObject"]
    resources = [for prefix in local.bronze_writes.transform : "${module.lake.arn}/${prefix}*"]
  }

  # The Converse API is authorised as InvokeModel, on these models only.
  statement {
    sid       = "InvokeEnrichmentModels"
    actions   = ["bedrock:InvokeModel"]
    resources = local.bedrock_model_arns
  }

  # dbt tables, serving exports (the news chat's stories under ask/) and the run lock.
  statement {
    sid = "WriteWarehouse"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:DeleteObject",
      "s3:AbortMultipartUpload",
      "s3:ListMultipartUploadParts",
    ]
    resources = [for prefix in ["warehouse", "serving", "ask", "pipeline"] : "${module.lake.arn}/${prefix}/*"]
  }

  statement {
    sid = "QueryResults"
    actions = [
      "s3:GetBucketLocation",
      "s3:ListBucket",
      "s3:GetObject",
      "s3:PutObject",
      "s3:AbortMultipartUpload",
      "s3:ListMultipartUploadParts",
    ]
    resources = [module.athena_results.arn, "${module.athena_results.arn}/*"]
  }
}

# EventBridge Scheduler assumes this role to invoke the functions.
data "aws_iam_policy_document" "scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [var.account_id]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "worldvision-scheduler"
  description        = "Lets EventBridge Scheduler invoke the WorldVision pipeline functions"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
}

data "aws_iam_policy_document" "scheduler" {
  statement {
    actions   = ["lambda:InvokeFunction"]
    resources = [for name in values(local.function_names) : "arn:aws:lambda:${var.region}:${var.account_id}:function:${name}"]
  }
}

resource "aws_iam_role_policy" "scheduler" {
  name   = "invoke-pipeline"
  role   = aws_iam_role.scheduler.id
  policy = data.aws_iam_policy_document.scheduler.json
}
