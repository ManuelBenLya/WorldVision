# Pipeline alerts (CloudWatch alarms on the Lambda functions, in pipeline.tf) go through
# this topic. AWS sends a confirmation email that must be accepted before any alert arrives.
# Not encrypted: alarms cannot publish to a topic encrypted with the AWS managed SNS key,
# and a customer key costs $1/month. Alerts carry no sensitive data.
resource "aws_sns_topic" "alerts" {
  name = "worldvision-alerts"
}

resource "aws_sns_topic_subscription" "alerts_email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

locals {
  budget_alerts = [
    { type = "ACTUAL", threshold = 50 },
    { type = "ACTUAL", threshold = 80 },
    { type = "ACTUAL", threshold = 100 },
    { type = "FORECASTED", threshold = 100 },
  ]
}

# Bedrock on its own (ADR-0009): the headline classification costs about $11 a month and
# the news chat at most about $6.40 (ADR-0014: $5 a month of questions, weekly examples),
# so this fires if a bug or a backlog makes either call its models far more than planned.
resource "aws_budgets_budget" "bedrock" {
  name         = "worldvision-bedrock"
  budget_type  = "COST"
  limit_amount = format("%.1f", var.bedrock_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_filter {
    name   = "Service"
    values = ["Amazon Bedrock"]
  }

  cost_types {
    include_credit = false
    include_refund = false
  }

  dynamic "notification" {
    for_each = local.budget_alerts

    content {
      notification_type          = notification.value.type
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value.threshold
      threshold_type             = "PERCENTAGE"
      subscriber_email_addresses = [var.alert_email]
    }
  }
}

resource "aws_budgets_budget" "monthly" {
  name         = "worldvision-monthly"
  budget_type  = "COST"
  limit_amount = format("%.1f", var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  # On the free plan credits pay for everything. Counting them would keep the budget at
  # zero and the alerts silent, so it tracks spend before credits.
  cost_types {
    include_credit = false
    include_refund = false
  }

  # Emails go straight to the address, not through SNS: they need no confirmation, so
  # cost alerts work even if the topic subscription is never accepted.
  dynamic "notification" {
    for_each = local.budget_alerts

    content {
      notification_type          = notification.value.type
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value.threshold
      threshold_type             = "PERCENTAGE"
      subscriber_email_addresses = [var.alert_email]
    }
  }
}
