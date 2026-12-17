# The public news chat (ADR-0014). Its Lambda function (`ask` in pipeline.tf) answers
# behind CloudFront: the browser posts to /api/ask on the app's own address, CloudFront
# signs the request to the function URL (origin access control), and the function URL
# accepts only signed requests. The limits that keep it cheap (questions per visitor,
# dollars per day, answers at once) live in a DynamoDB table; the daily example answers in
# the lake, served at /serving/ask/examples.json. The CloudFront side is in web.tf.

locals {
  ask_deployed = contains(keys(local.deployed_functions), "ask")
  ask_origin   = "ask"

  # The router, the answering model (Kimi K3.1 through its global inference profile, which
  # routes to any region) and the embeddings of the search words.
  ask_model_arns = [
    "arn:aws:bedrock:${var.region}::foundation-model/openai.gpt-oss-120b-1:0",
    "arn:aws:bedrock:${var.region}::foundation-model/amazon.titan-embed-text-v2:0",
    "arn:aws:bedrock:${var.region}:${var.account_id}:inference-profile/global.moonshotai.kimi-k3.1",
    "arn:aws:bedrock:${var.region}::foundation-model/moonshotai.kimi-k3.1",
    "arn:aws:bedrock:::foundation-model/moonshotai.kimi-k3.1",
  ]
}

# On demand: a few hundred requests a day cost nothing. Items expire through `expires`.
resource "aws_dynamodb_table" "ask" {
  name         = "worldvision-ask"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"

  attribute {
    name = "pk"
    type = "S"
  }

  ttl {
    attribute_name = "expires"
    enabled        = true
  }
}

data "aws_iam_policy_document" "ask" {
  source_policy_documents = [data.aws_iam_policy_document.pipeline_common["ask"].json]

  # The stories the transformation exports for it, and the example answers.
  statement {
    sid       = "ReadStories"
    actions   = ["s3:GetObject"]
    resources = ["${module.lake.arn}/ask/*", "${module.lake.arn}/serving/ask/*"]
  }

  statement {
    sid       = "WriteExamples"
    actions   = ["s3:PutObject"]
    resources = ["${module.lake.arn}/serving/ask/*"]
  }

  statement {
    sid       = "Limits"
    actions   = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem"]
    resources = [aws_dynamodb_table.ask.arn]
  }

  statement {
    sid       = "InvokeChatModels"
    actions   = ["bedrock:InvokeModel"]
    resources = local.ask_model_arns
  }
}

resource "aws_lambda_function_url" "ask" {
  count = local.ask_deployed ? 1 : 0

  function_name      = aws_lambda_function.pipeline["ask"].function_name
  authorization_type = "AWS_IAM"
}

# CloudFront may call the function through its URL, and only for this distribution. A
# function URL needs both permissions.
resource "aws_lambda_permission" "cloudfront_ask_url" {
  count = local.ask_deployed ? 1 : 0

  statement_id           = "CloudFrontInvokesFunctionUrl"
  action                 = "lambda:InvokeFunctionUrl"
  function_name          = aws_lambda_function.pipeline["ask"].function_name
  principal              = "cloudfront.amazonaws.com"
  source_arn             = aws_cloudfront_distribution.web.arn
  function_url_auth_type = "AWS_IAM"
}

resource "aws_lambda_permission" "cloudfront_ask" {
  count = local.ask_deployed ? 1 : 0

  statement_id             = "CloudFrontInvokesFunction"
  action                   = "lambda:InvokeFunction"
  function_name            = aws_lambda_function.pipeline["ask"].function_name
  principal                = "cloudfront.amazonaws.com"
  source_arn               = aws_cloudfront_distribution.web.arn
  invoked_via_function_url = true
}

resource "aws_cloudfront_origin_access_control" "lambda" {
  name                              = "worldvision-lambda"
  description                       = "CloudFront signs its requests to the chat's function URL (SigV4)"
  origin_access_control_origin_type = "lambda"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

data "aws_cloudfront_cache_policy" "disabled" {
  name = "Managed-CachingDisabled"
}

# What the function needs from the request: its body's type and the anonymous id the
# visitor's browser keeps (x-visitor-id), for the per-visitor limit. Not the viewer's IP
# address: behind carrier-grade NAT it changes between connections and strangers share it.
# Not the Host header: the function URL must see its own. The body's hash
# (x-amz-content-sha256, which the browser computes) is not listed: CloudFront may not
# forward it by policy, and uses it to sign the request itself.
resource "aws_cloudfront_origin_request_policy" "ask" {
  name    = "worldvision-ask"
  comment = "The chat API: body type and the browser's anonymous visitor id"

  cookies_config {
    cookie_behavior = "none"
  }
  headers_config {
    header_behavior = "whitelist"
    headers {
      items = ["content-type", "x-visitor-id"]
    }
  }
  query_strings_config {
    query_string_behavior = "none"
  }
}
