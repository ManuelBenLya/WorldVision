# The serverless pipeline (ADR-0006): one container image in ECR, the Lambda functions
# that run it with different handlers, and alarms on them. The schedules that start the
# functions are in schedules.tf, their permissions in pipeline_iam.tf. The news chat's
# function (ADR-0014) runs the same image; what only it needs is in ask.tf.
#
# The functions need an image to exist, so a first apply creates only the repository:
# `make aws-image` then pushes an image and writes its tag to pipeline.auto.tfvars
# (git-ignored), and the next plan creates the functions with it.

resource "aws_ecr_repository" "pipeline" {
  name = "worldvision-pipeline"
  # Tags are never moved: each one names exactly one build (`make aws-image`).
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_lifecycle_policy" "pipeline" {
  repository = aws_ecr_repository.pipeline.name

  # Storage beyond 500 MB a month is billed. A few images are enough to roll back.
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last ${var.pipeline_images_to_keep} images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = var.pipeline_images_to_keep
      }
      action = { type = "expire" }
    }]
  })
}

data "aws_ecr_image" "pipeline" {
  count = var.pipeline_image_tag == null ? 0 : 1

  repository_name = aws_ecr_repository.pipeline.name
  image_tag       = var.pipeline_image_tag
}

locals {
  # Memory also sets the CPU share. Sizes were checked against "Max Memory Used" in the
  # logs; all of them together stay within the 400,000 GB-seconds a month Lambda gives
  # for free.
  functions = {
    ingest = {
      description = "Ingest one GDELT feed into bronze (every 15 minutes)"
      # A scheduled window peaks near 550 MB; a one-day GKG backfill (8 slots parsed at
      # once) needs more than 1 GB.
      memory  = 1536
      timeout = 300
      # The next run's window overlaps this one, so a failed run heals itself.
      retries = 0
      # Unreserved: the two feeds run side by side.
      reserved = -1
      # Two invocations (events, GKG) every 15 minutes: alarm when most of an hour fails.
      alarm = { period = 900, evaluation_periods = 4, datapoints_to_alarm = 3 }
    }
    transform = {
      description = "dbt on Athena and the serving export (hourly map path, daily build)"
      memory      = 1024
      timeout     = 900
      # The next hourly run catches up; a retry could overlap it.
      retries = 0
      # One run at a time, as the S3 lock in handlers.py also ensures: a scheduled run
      # that meets a running one is throttled and retried by Lambda within the hour.
      reserved = 1
      alarm    = { period = 3600, evaluation_periods = 1, datapoints_to_alarm = 1 }
    }
    slow_sources = {
      description = "Refresh World Bank and UCDP in bronze (monthly)"
      memory      = 2048
      timeout     = 900
      retries     = 1
      reserved    = -1
      alarm       = { period = 3600, evaluation_periods = 1, datapoints_to_alarm = 1 }
    }
    ask = {
      description = "The news chat's API behind CloudFront /api/*, and its daily examples"
      # The week's stories and their vectors stay in memory between requests; more memory
      # is also more CPU for the vector search.
      memory  = 2048
      timeout = 90
      # A retry of the daily examples would pay for them twice.
      retries = 0
      # The 2 answer slots (ask/limits.py), the daily examples (they take no slot) and
      # one for the quota and refusals: a burst of requests runs no more than that, and
      # cannot take the pipeline's concurrency. Beyond it, Lambda answers 429.
      reserved = 4
      alarm    = { period = 3600, evaluation_periods = 1, datapoints_to_alarm = 1 }
    }
  }

  # Settings beyond the lake and the Athena workgroup, which every function gets.
  function_env = {
    ask = { WORLDVISION_ASK_TABLE = aws_dynamodb_table.ask.name }
  }

  function_names = { for key in keys(local.functions) : key => "worldvision-${replace(key, "_", "-")}" }

  # Nothing to run until an image has been pushed.
  deployed_functions = var.pipeline_image_tag == null ? {} : local.functions
  pipeline_image_uri = (
    var.pipeline_image_tag == null ? null :
    "${aws_ecr_repository.pipeline.repository_url}@${data.aws_ecr_image.pipeline[0].image_digest}"
  )
}

# Created before the functions, or Lambda would create them without a retention period.
resource "aws_cloudwatch_log_group" "pipeline" {
  for_each = local.functions

  name              = "/aws/lambda/${local.function_names[each.key]}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "pipeline" {
  for_each = local.deployed_functions

  function_name = local.function_names[each.key]
  description   = each.value.description
  role          = aws_iam_role.pipeline[each.key].arn
  package_type  = "Image"
  # By digest, so each pushed image is a change Terraform sees and applies.
  image_uri     = local.pipeline_image_uri
  architectures = ["x86_64"]
  memory_size   = each.value.memory
  timeout       = each.value.timeout
  # -1: no reservation, the account's unreserved pool.
  reserved_concurrent_executions = each.value.reserved

  image_config {
    command = ["handlers.${each.key}"]
  }

  # No VPC: the functions only call public endpoints (GDELT, S3, Athena), and a VPC
  # would need a NAT gateway (about $32 a month).
  environment {
    variables = merge(
      {
        WORLDVISION_LAKE_URI         = "s3://${module.lake.name}"
        WORLDVISION_ATHENA_WORKGROUP = aws_athena_workgroup.this.name
      },
      lookup(local.function_env, each.key, {}),
    )
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.pipeline[each.key].name
  }
}

# EventBridge Scheduler invokes the functions asynchronously; these are Lambda's retries
# when the function itself fails.
resource "aws_lambda_function_event_invoke_config" "pipeline" {
  for_each = aws_lambda_function.pipeline

  function_name                = each.value.function_name
  maximum_retry_attempts       = local.functions[each.key].retries
  maximum_event_age_in_seconds = 3600
}

# Any failure (an exception or a timeout) counts as an error.
resource "aws_cloudwatch_metric_alarm" "pipeline_errors" {
  for_each = aws_lambda_function.pipeline

  alarm_name          = "${each.value.function_name}-errors"
  alarm_description   = "${each.value.function_name} is failing. Logs: ${aws_cloudwatch_log_group.pipeline[each.key].name}"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = each.value.function_name }
  statistic           = "Sum"
  period              = local.functions[each.key].alarm.period
  evaluation_periods  = local.functions[each.key].alarm.evaluation_periods
  datapoints_to_alarm = local.functions[each.key].alarm.datapoints_to_alarm
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# Errors cannot reveal a pipeline that stopped running (a disabled or broken schedule):
# this alarm fires when the transformation has not run for two hours.
resource "aws_cloudwatch_metric_alarm" "transform_stalled" {
  count = var.pipeline_schedules_enabled && var.pipeline_image_tag != null ? 1 : 0

  alarm_name          = "${local.function_names.transform}-stalled"
  alarm_description   = "${local.function_names.transform} has not run for two hours: check the EventBridge schedules."
  namespace           = "AWS/Lambda"
  metric_name         = "Invocations"
  dimensions          = { FunctionName = local.function_names.transform }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 2
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}
