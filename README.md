# Research Radar

Finds open problems in recent AI papers and engineering blogs: limitations that several authors mention and nobody claims to have solved. The first topic is the security and reliability of AI agents.

It runs on AWS with no always-on resources, for an estimated $2 a month. See [docs/architecture.md](docs/architecture.md) for the design, costs and decisions, and [docs/analysis.md](docs/analysis.md) for how the gaps are found.

Status: **stopped on 27 December 2026.** The pipeline works, but the method does not find gaps worth acting on. See [the conclusion](docs/analysis.md#conclusion). The AWS resources and the data were deleted the same day. The code still deploys, but the papers would have to be loaded again. The latest ranking was only run from a PC.

## Layout

| Path | Content |
|---|---|
| `src/radar/collect.py` | Finds new items and stores their text |
| `src/radar/process.py` | Extracts the problem, claims and limitations, and creates the vectors |
| `src/radar/analyze.py` | Finds recurring unsolved limitations and writes the report |
| `src/radar/feeds.json` | Blogs to read |
| `infra/` | Terraform |
| `tools/` | Training of the filter, and the bridge experiment |
| `docs/` | Architecture, analysis method and [experiments](docs/experiments/cross-domain-bridges.md) |

## Test

The tests run offline and need no AWS account.

```sh
uv run pytest
```

## Deploy

Needs Terraform 1.6 or later and an AWS CLI profile for the target account.

First check that your account can use the models in `infra/variables.tf`. AWS gives some accounts a quota of 0 for recent models, such as Claude Haiku 5.5, which causes the error "not available for this account". Service Quotas refuses requests below the standard value, so only AWS Support can lift it:

```sh
aws service-quotas list-service-quotas --service-code bedrock --region us-east-1 --profile <profile> --query "Quotas[?contains(QuotaName, 'GLM 4.7 Flash') || contains(QuotaName, 'Ergo 1.0')].[QuotaName, Value]" --output table
```

Any Bedrock model with structured output works. For models without an effort setting, set `extraction_effort` or `judge_effort` to an empty string.

Then:

```sh
cd infra
cp terraform.tfvars.example terraform.tfvars   # then fill it in
terraform init
terraform plan -out radar.tfplan
terraform apply radar.tfplan
```

Click the confirmation link that AWS sends by email, or no report will arrive.

State is stored locally and ignored by Git. Move it to an S3 backend before adding CI.

## Monitor

`terraform output dashboard_url` gives the link to the CloudWatch dashboard. It opens on the last 24 hours, which covers last night's run. To follow a run live, choose a shorter range and turn on auto-refresh.

- **Latest activity** shows the progress of the current run, line by line. Collecting comes first and is slow, because arXiv allows one request every 3 seconds.
- **Collect runs** shows how many items each run found and selected, and which sources failed.
- **Errors and warnings** shows the cause of each failure. A failed item is tried again by the next run that covers its publication date.

The cost widgets estimate what each task costs in US cents: collecting, extraction, embedding and judging. They multiply the recorded tokens and Lambda time by the list prices in `infra/variables.tf` (`model_prices`) and `infra/dashboard.tf`. They ignore the free tier and leave out Step Functions, storage, S3 requests and logs. The AWS bill is the reference.

"Running" counts the runs that started in the selected range and have not finished, so the range must include the start of the run. Token counts and model costs include any other use of the same model in the account.

## First run

Both schedules are off by default. `nightly_enabled = true` starts collecting new items every night at 2:00. Before turning on the weekly report, check the method on a past month. [analysis.md](docs/analysis.md#october-2026-results) has the results for October 2026.

1. Load October one week at a time by starting the nightly state machine with each range. Run the same range again until `Collect` returns an empty `items` list, or only items that keep failing.

   ```json
   {"from": "2026-10-01", "to": "2026-10-07", "max_items": 200}
   ```

2. Invoke the `research-radar-analyze` function as if it were 31 October:

   ```json
   {"cutoff": "2026-10-31", "notify": false}
   ```

3. Read `reports/backtest/2026-10-31.md` in the data bucket. Check every entry by hand.
4. Adjust `max_distance` and `min_items` if groups look too broad or too narrow, then repeat step 2.
5. When the results are useful, set `weekly_enabled = true`.
