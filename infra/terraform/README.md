# Infrastructure (Terraform)

Everything WorldVision runs on AWS is declared here ([ADR-0006](../../docs/adr/0006-aws-serverless-lakehouse.md)).
Terraform compares these files with what exists in the account and creates, changes or
deletes resources until both match. Nothing is created by hand in the console.

## Layout

| Directory | What it creates | State |
|---|---|---|
| `bootstrap/` | The S3 bucket that stores Terraform state | Local file, git-ignored |
| `platform/` | Lake and Athena results buckets, Glue databases and bronze tables, Athena workgroup, the pipeline (ECR, Lambda, EventBridge schedules, alarms), the web app (bucket and CloudFront), budget and alerts | In the bootstrap bucket |
| `modules/private-bucket/` | Reusable private bucket: no public access, SSE-S3, HTTPS only, plus any policy statements the caller adds | — |

Terraform keeps a **state file** recording which real resource each block created. The
platform state lives in S3, versioned and locked with a lock file, so it survives the
laptop and two runs cannot overlap. Bootstrap keeps its state locally because it creates
that very bucket.

## First-time setup

Prerequisites: Terraform 1.11 or later, and an AWS CLI profile named `worldvision` for an
IAM user (never the root user). The Makefile sets `AWS_PROFILE=worldvision` on every
command, and the provider refuses to run against any account other than `account_id`.

1. Copy `bootstrap/terraform.tfvars.example` and `platform/terraform.tfvars.example` to
   `terraform.tfvars` in the same directories and fill them in. They are git-ignored:
   the account number and the alert email stay out of the repository.
2. `make tf-bootstrap`: creates the state bucket. Terraform shows the plan and asks for
   `yes`.
3. `make tf-init`: writes `platform/backend.hcl` (git-ignored) and connects the platform
   stack to the state bucket.
4. `make tf-plan`, read the plan, then `make tf-apply`.
5. Accept the "AWS Notification - Subscription Confirmation" email, or pipeline alarms
   will not reach you. Budget alerts are sent directly and need no confirmation.

## Day to day

```bash
make tf-plan     # what would change, saved to platform/tfplan
make tf-apply    # apply exactly that saved plan
make tf-check    # fmt + validate, no credentials needed (what CI runs)
make lake-sync   # upload local bronze files missing from the S3 lake
make dbt-build-aws  # dbt build on Athena from the S3 lake (ARGS='-s fct_events+' to narrow it)
make parity      # build the fixtures on DuckDB and on Athena, compare every model
make aws-image   # build and push the pipeline image (see The pipeline below)
make aws-run FN=transform EVENT='{"mode": "hourly"}'  # run a pipeline function now
```

dbt creates its tables itself, as Iceberg tables in the `staging`, `intermediate`, `marts`
and `reference` Glue databases, with their data under `s3://<lake>/warehouse/`. `make
parity` works in `parity_*` databases and under `s3://<lake>/parity/`, overwritten on every
run.

The bronze table columns come from `platform/bronze_tables.json`, generated from the
ingestion code. After changing what ingestion writes, run `make bronze-schema`, then plan
and apply.

Read every plan before applying it: `+` creates, `~` changes in place, `-/+` replaces
(deletes and recreates), `-` deletes. Watch for unexpected replacements of buckets.

If something is changed by hand in the console, the next plan shows it as drift and
offers to undo it. Make the change in code instead.

## The pipeline

One container image runs as three Lambda functions (`orchestration/aws/`), started by
EventBridge Scheduler: GDELT ingestion every 15 minutes, the dbt map path on Athena every
hour (the full build with tests daily at 03:25 UTC), World Bank and UCDP monthly. Each
transformation ends by unloading the serving marts to `s3://<lake>/serving/`.

The functions need an image before they can exist, so the first deployment takes two
rounds:

1. `make tf-plan` and `make tf-apply`: the ECR repository, roles and log groups.
2. `make aws-image`: builds the image, pushes it and records its tag in
   `platform/pipeline.auto.tfvars` (git-ignored).
3. `make tf-plan` and `make tf-apply` again: the functions, alarms and schedules, the
   schedules still disabled.
4. Try each function by hand: `make aws-run FN=ingest EVENT='{"feed": "events"}'`,
   `make aws-run FN=transform EVENT='{"mode": "daily"}'`, `make aws-run FN=slow_sources EVENT='{}'`.
5. Set `pipeline_schedules_enabled = true` in `platform/terraform.tfvars`, plan and apply.

Code changes reach AWS the same way: `make aws-image`, then plan and apply (the functions
point at the image by digest). Logs are in CloudWatch under `/aws/lambda/worldvision-*`
for 14 days; errors and a transformation that stops running email the alerts topic.

After loading older days into bronze (a backfill), the hourly runs will not see them:
they read only the last `bronze_lookback_days`. Run
`make aws-run FN=transform EVENT='{"mode": "daily", "vars": {"bronze_lookback_days": 10}}'`
once.

## The web app

`platform/web.tf` puts the web app's build and the serving exports behind one CloudFront
distribution ([ADR-0007](../../docs/adr/0007-static-web-front-end.md)). Both buckets stay
private: CloudFront reads them with origin access control, and the lake's policy grants it
`serving/*` only. The public address is the `web_url` output.

```bash
make web-deploy  # build web/, upload it to the web_bucket output, print the address
```

Deploying uploads the hashed assets first, then `index.html`, then removes assets no
build refers to. A new serving run needs no deploy: the app polls the manifest. Changes to
`web.tf` (headers, cache rules) take a few minutes to reach every edge after `tf-apply`.

### A custom domain

The app can also be served on a domain of your own, through a certificate from ACM (free,
in us-east-1, where CloudFront takes them) and SNI. Whoever runs the domain's DNS has to
publish two records, so it takes two applies:

1. Set `web_domain` in `terraform.tfvars`, then `make tf-plan` and `make tf-apply`. This
   requests the certificate. `terraform output web_domain_records` lists the records to
   publish: a CNAME from the domain to the distribution and the certificate's validation
   CNAME.
2. Once both are published, set `web_domain_enabled = true`, then `tf-plan` and
   `tf-apply`. The apply waits for the certificate to be issued, then adds the domain to
   the distribution. `web_url` then shows the domain; the `*.cloudfront.net` address
   keeps working.

ACM renews the certificate on its own for as long as the validation record stays published.

## Cost guardrails

- Budget of $18 a month, measured **before credits** (credits would hide all spend on the
  free plan), with email alerts at 50 %, 80 % and 100 % of actual spend and at 100 % of
  the forecast. The pipeline costs about $6 a month plus about $9 of Bedrock.
- A second budget of $12 a month watches Bedrock alone (the map headlines, ADR-0011).
- The Athena workgroup enforces its settings and cancels any query scanning more than
  `athena_bytes_scanned_cutoff_gb` (5 GiB, at most $0.025).
- Athena query results expire after 7 days, old state versions after 90.
- CloudFront uses the cheapest price class (North America and Europe edges); the always-free
  tier covers 1 TB and 10 million requests a month. Pay-as-you-go has no hard cap, so the
  budget alerts are the guard against abusive traffic.
- No KMS customer keys, NAT gateways, Secrets Manager secrets or Glue crawlers.

## Tearing everything down

The free plan ends around 2027-04-08 (ADR-0006). To remove every resource:

1. In `platform/terraform.tfvars` set `lake_force_destroy = true`, then `make tf-plan` and
   `make tf-apply` (the lake bucket can then be deleted with its data).
2. `AWS_PROFILE=worldvision terraform -chdir=infra/terraform/platform destroy`
3. Delete the `parity_*` Glue databases left by `make parity`, which Terraform does not
   manage: `aws glue delete-database --name <name>` for each one.
4. Empty the state bucket (it keeps old versions), then
   `AWS_PROFILE=worldvision terraform -chdir=infra/terraform/bootstrap destroy`.

The lake can be rebuilt from the GDELT, World Bank and UCDP archives.
