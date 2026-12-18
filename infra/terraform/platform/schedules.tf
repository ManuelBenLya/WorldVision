# When the pipeline runs (ADR-0006). Times are UTC. Every event carries the scheduled
# time, so a run that starts late still processes the interval it was planned for.
#
# Off until pipeline_schedules_enabled is true: the functions can be tested by hand first
# (`make aws-run`).

locals {
  schedules = {
    # GDELT publishes a slot every 15 minutes, a few minutes after its time.
    ingest-events = {
      function    = "ingest"
      expression  = "cron(2/15 * * * ? *)"
      description = "GDELT events into bronze"
      input       = { feed = "events" }
    }
    ingest-gkg = {
      function    = "ingest"
      expression  = "cron(2/15 * * * ? *)"
      description = "GDELT GKG (headlines, images) into bronze"
      input       = { feed = "gkg" }
    }
    # The map path every hour, after the :17 ingestion, except at 03:25 when the daily
    # build runs: two transformations never start together.
    transform-hourly = {
      function    = "transform"
      expression  = "cron(25 0-2,4-23 * * ? *)"
      description = "dbt map path on Athena and serving export"
      input       = { mode = "hourly" }
    }
    transform-daily = {
      function    = "transform"
      expression  = "cron(25 3 * * ? *)"
      description = "Full dbt build with tests, Iceberg compaction and serving export"
      input       = { mode = "daily" }
    }
    # The news chat's example questions (ADR-0014), answered with the stories of the
    # daily build's export. Weekly, on Mondays: daily ones (about $10 a month) would leave
    # the free plan's credits short of April 2027 (ADR-0014 amendment).
    ask-examples = {
      function    = "ask"
      expression  = "cron(10 4 ? * MON *)"
      description = "Answer the news chat's example questions"
      input       = { mode = "examples" }
    }
    slow-sources = {
      function    = "slow_sources"
      expression  = "cron(0 5 1 * ? *)"
      description = "World Bank and UCDP into bronze; the next daily build picks them up"
      input       = {}
    }
  }
}

resource "aws_scheduler_schedule_group" "pipeline" {
  name = "worldvision"
}

resource "aws_scheduler_schedule" "pipeline" {
  for_each = var.pipeline_image_tag == null ? {} : local.schedules

  name                         = each.key
  group_name                   = aws_scheduler_schedule_group.pipeline.name
  description                  = each.value.description
  schedule_expression          = each.value.expression
  schedule_expression_timezone = "UTC"
  state                        = var.pipeline_schedules_enabled ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.pipeline[each.value.function].arn
    role_arn = aws_iam_role.scheduler.arn
    # jsonencode escapes < and > (as < and >), and the scheduler would then pass
    # the placeholder through untouched, so it is put in after encoding.
    input = replace(
      jsonencode(merge(each.value.input, { scheduled_time = "SCHEDULED_TIME" })),
      "SCHEDULED_TIME",
      "<aws.scheduler.scheduled-time>",
    )

    # Retries of the invocation itself (e.g. throttling), not of a failed run.
    retry_policy {
      maximum_retry_attempts       = 3
      maximum_event_age_in_seconds = 600
    }
  }
}
