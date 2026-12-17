# The public web app (ADR-0007): the static Vite build in a private bucket and the serving
# exports in the lake, both behind one CloudFront distribution that reads them with origin
# access control. Nothing in S3 is public, and the bucket names (which hold the account
# number) never appear in a public URL: the app fetches /serving/... from its own origin.

locals {
  web_origin   = "web"
  lake_origin  = "lake"
  carto_origin = "https://basemaps.cartocdn.com https://*.basemaps.cartocdn.com"

  # Outlet images come from any news site; the basemap (styles, tiles, glyphs, sprites)
  # from CARTO; MapLibre starts its worker from a blob: URL.
  content_security_policy = join("; ", [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob: https:",
    "connect-src 'self' ${local.carto_origin}",
    "worker-src 'self' blob:",
    "font-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'none'",
    "frame-ancestors 'none'",
  ])

  # Browser caching per behaviour, on top of the same security headers. Runs never change
  # once written (a new export is a new run_id), the manifest changes every hour.
  web_cache_control = {
    default   = null
    manifest  = "no-cache"
    immutable = "public, max-age=31536000, immutable"
  }
}

module "web" {
  source = "../modules/private-bucket"

  name = "${local.bucket_prefix}-web"
  # Only build output, which `make web-deploy` uploads again.
  force_destroy = true

  policy_documents = [data.aws_iam_policy_document.cloudfront_reads_web.json]
}

data "aws_iam_policy_document" "cloudfront_reads_web" {
  statement {
    sid       = "CloudFrontReadsTheWebApp"
    actions   = ["s3:GetObject"]
    resources = ["${module.web.arn}/*"]

    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.web.arn]
    }
  }
}

data "aws_iam_policy_document" "cloudfront_reads_serving" {
  statement {
    sid       = "CloudFrontReadsServingExports"
    actions   = ["s3:GetObject"]
    resources = ["${module.lake.arn}/serving/*"]

    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.web.arn]
    }
  }
}

resource "aws_cloudfront_origin_access_control" "s3" {
  name                              = "worldvision-s3"
  description                       = "CloudFront signs its S3 requests (SigV4)"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_function" "spa_routes" {
  name    = "worldvision-spa-routes"
  runtime = "cloudfront-js-2.0"
  comment = "Serve index.html for the web app's routes"
  publish = true
  code    = file("${path.module}/functions/spa_routes.js")
}

data "aws_cloudfront_cache_policy" "optimized" {
  name = "Managed-CachingOptimized"
}

resource "aws_cloudfront_cache_policy" "manifest" {
  name        = "worldvision-serving-manifest"
  comment     = "The serving manifest changes every hour: edges keep it for a minute"
  min_ttl     = 0
  default_ttl = 60
  max_ttl     = 60

  parameters_in_cache_key_and_forwarded_to_origin {
    enable_accept_encoding_gzip   = true
    enable_accept_encoding_brotli = true

    cookies_config {
      cookie_behavior = "none"
    }
    headers_config {
      header_behavior = "none"
    }
    query_strings_config {
      query_string_behavior = "none"
    }
  }
}

resource "aws_cloudfront_response_headers_policy" "web" {
  for_each = local.web_cache_control

  name    = "worldvision-web-${each.key}"
  comment = "Security headers${each.value == null ? "" : ", Cache-Control: ${each.value}"}"

  security_headers_config {
    content_security_policy {
      content_security_policy = local.content_security_policy
      override                = true
    }
    strict_transport_security {
      access_control_max_age_sec = 31536000
      include_subdomains         = true
      override                   = true
    }
    content_type_options {
      override = true
    }
    frame_options {
      frame_option = "DENY"
      override     = true
    }
    referrer_policy {
      referrer_policy = "strict-origin-when-cross-origin"
      override        = true
    }
  }

  custom_headers_config {
    items {
      header   = "Permissions-Policy"
      value    = "camera=(), microphone=(), geolocation=()"
      override = true
    }

    dynamic "items" {
      for_each = each.value == null ? [] : [each.value]
      content {
        header   = "Cache-Control"
        value    = items.value
        override = true
      }
    }
  }
}

# Optional custom domain, in two steps: web_domain requests the certificate, whose DNS
# validation record goes to whoever runs the domain's DNS (web_domain_records); once it is
# published, web_domain_enabled waits for the certificate and serves the app on the domain.
resource "aws_acm_certificate" "web" {
  count    = var.web_domain == null ? 0 : 1
  provider = aws.us_east_1

  domain_name       = var.web_domain
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_acm_certificate_validation" "web" {
  count    = var.web_domain_enabled ? 1 : 0
  provider = aws.us_east_1

  certificate_arn = aws_acm_certificate.web[0].arn
}

resource "aws_cloudfront_distribution" "web" {
  enabled             = true
  comment             = "WorldVision web app"
  aliases             = var.web_domain_enabled ? [var.web_domain] : []
  default_root_object = "index.html"
  http_version        = "http2and3"
  is_ipv6_enabled     = true
  # North America and Europe edges: the cheapest class, and the free tier covers it.
  price_class = "PriceClass_100"

  origin {
    origin_id                = local.web_origin
    domain_name              = module.web.regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.s3.id
  }

  # Paths keep their /serving prefix, which is where the exports live in the lake.
  origin {
    origin_id                = local.lake_origin
    domain_name              = module.lake.regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.s3.id
  }

  # The news chat's function URL (ask.tf), once the function exists.
  dynamic "origin" {
    for_each = local.ask_deployed ? [aws_lambda_function_url.ask[0]] : []

    content {
      origin_id                = local.ask_origin
      domain_name              = split("/", origin.value.function_url)[2]
      origin_access_control_id = aws_cloudfront_origin_access_control.lambda.id

      custom_origin_config {
        http_port              = 80
        https_port             = 443
        origin_protocol_policy = "https-only"
        origin_ssl_protocols   = ["TLSv1.2"]
        # The longest CloudFront allows without a quota increase. An answer takes 15
        # seconds at the median and 24 at the 90th percentile (ADR-0014).
        origin_read_timeout = 60
      }
    }
  }

  # The app: index.html is uploaded with no-cache, hashed assets as immutable.
  default_cache_behavior {
    target_origin_id           = local.web_origin
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.optimized.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.web["default"].id

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.spa_routes.arn
    }
  }

  ordered_cache_behavior {
    path_pattern               = "/serving/_manifest.json"
    target_origin_id           = local.lake_origin
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = aws_cloudfront_cache_policy.manifest.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.web["manifest"].id
  }

  # The chat's example answers, written once a day.
  ordered_cache_behavior {
    path_pattern               = "/serving/ask/*"
    target_origin_id           = local.lake_origin
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = aws_cloudfront_cache_policy.manifest.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.web["manifest"].id
  }

  # The chat's API: never cached. CloudFront accepts POST only with every method; the
  # function answers 405 to the others.
  dynamic "ordered_cache_behavior" {
    for_each = local.ask_deployed ? ["/api/*"] : []

    content {
      path_pattern               = ordered_cache_behavior.value
      target_origin_id           = local.ask_origin
      viewer_protocol_policy     = "https-only"
      allowed_methods            = ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"]
      cached_methods             = ["GET", "HEAD"]
      compress                   = true
      cache_policy_id            = data.aws_cloudfront_cache_policy.disabled.id
      origin_request_policy_id   = aws_cloudfront_origin_request_policy.ask.id
      response_headers_policy_id = aws_cloudfront_response_headers_policy.web["default"].id
    }
  }

  ordered_cache_behavior {
    path_pattern               = "/serving/runs/*"
    target_origin_id           = local.lake_origin
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.optimized.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.web["immutable"].id
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  # SNI only: a dedicated IP certificate costs $600 a month.
  viewer_certificate {
    cloudfront_default_certificate = !var.web_domain_enabled
    acm_certificate_arn            = var.web_domain_enabled ? aws_acm_certificate_validation.web[0].certificate_arn : null
    ssl_support_method             = var.web_domain_enabled ? "sni-only" : null
    minimum_protocol_version       = var.web_domain_enabled ? "TLSv1.2_2021" : null
  }
}
