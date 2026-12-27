# Target architecture

Status: **stopped, AWS resources deleted** on 27 December 2026. The method did not work: see [the conclusion](analysis.md#conclusion). The public site and search were not built. [architecture.drawio](architecture.drawio) is an editable version of the diagram.

Research Radar reads papers and engineering blogs, extracts the problem, claims and limitations of each one, and looks for limitations that keep coming back without anyone claiming to solve them.

## Diagram

Solid boxes are the first version. Dashed boxes come later.

```mermaid
flowchart LR
  sources[Public sources<br/>arXiv, Hugging Face, RSS]

  subgraph nightly[Every night: Step Functions]
    collect[Lambda: collect]
    process[Lambda: process<br/>one per item]
  end

  subgraph weekly[Every week]
    analyze[Lambda: analyze<br/>match, challenge, report]
  end

  s3[(S3<br/>text, extractions, reports)]
  vectors[(S3 Vectors<br/>problems, claims, limitations)]
  models[Bedrock<br/>small model + Titan V2]
  judge[Bedrock<br/>stronger model]
  email[SNS email]
  site[CloudFront site<br/>and search]

  sources --> collect
  collect -->|item ids| process
  collect --> s3
  process <--> models
  process --> s3
  process --> vectors
  s3 --> analyze
  vectors --> analyze
  analyze <--> judge
  analyze --> email
  analyze -.-> site

  style site stroke-dasharray: 5 5
```

EventBridge Scheduler starts both schedules. `collect` waits 3 seconds between arXiv requests. `analyze` also writes its report to S3 and searches arXiv for prior work. AWS Budgets sends cost alerts by email. A CloudWatch dashboard shows the progress, errors, token use and estimated cost by task.

## How a gap is found

`process` turns each item into a problem, claims and limitations, each with its own vector. `analyze` drops the limits of single studies, groups similar limitations, keeps those stated by several items, and asks a stronger model twice whether existing work solves them. See [analysis.md](analysis.md) for the steps, a diagram and the known limits.

## Acceptance test

Run `analyze` on a past month with a cutoff date and compare its report with later papers. The first version failed this test on October 2026. The later ones did not produce a list worth acting on either, so the project stopped: see [the conclusion](analysis.md#conclusion).

## Decisions

| Decision | Reason | Alternative rejected |
|---|---|---|
| S3 Vectors | No cost while idle | OpenSearch, Aurora: far more expensive for this size |
| One index with a `kind` field | One query can filter on kind and date | One index per kind: more to manage |
| S3 as the only database | An item is processed if its extraction file exists | DynamoDB: not needed yet |
| On-demand Bedrock calls | Simple; batch would save only cents at this volume | Batch: cheaper per token, but asynchronous with a minimum job size |
| Lambda outside any VPC | Only public sources and AWS APIs are called | VPC: would need a NAT gateway for internet access |
| `us-east-1` | Wide model choice; all the data is public | `ca-central-1`: works for S3 Vectors, but model choice should be checked |
| GLM 4.7 Flash to extract | Accurate, general statements at a low price in a small test | Nova Lite: returned section headings as limitations. Ministral 3 14B: returned invalid JSON once |
| Amazon Ergo 1.0 to judge | Right on three made-up cases (open, partly solved, solved) | Mistral Large 3: missed the partly solved case. Claude Sonnet 5.6: AWS gives this account no quota |
| Models set by variables | They can be compared and replaced | Hard-coded model IDs |

## Cost estimate

Assumes 1,200 items a month. The extraction cost is based on the October 2026 test. Judging 20 candidates cost $0.25 in a test in December.

| Item | Per month |
|---|---|
| Extraction, GLM 4.7 Flash at $0.07 in / $0.40 out per million tokens | $0.22 |
| Judging at most 20 candidates a week, Amazon Ergo 1.0 at $1 in / $3 out | $1.05 |
| Titan embeddings at $0.02 per million tokens | $0.01 |
| S3, S3 Vectors, Step Functions, Lambda, SNS | under $0.10 |
| **Total** | **about $1.40** |

Backfilling 1,000 items costs about $0.20 once.

Prices come from the AWS Price List for `us-east-1` in December 2026.

## Cost controls

- A maximum number of items per run, enforced in `collect`: 40 by default, 200 at most for a manual backfill. This is the real limit.
- A budget with email alerts. Billing data arrives hours late, so it warns but does not stop anything.
- No resource billed by the hour.
- No public endpoint in the first version. The later search endpoint needs a concurrency limit first.

## Security

- **Untrusted text:** papers and posts may contain instructions aimed at the model. The models can only fill in a fixed JSON form, and nothing they return is executed.
- **One IAM role per Lambda.** `collect` can only write raw text. `process` cannot write reports.
- **Account guard:** Terraform refuses to run in any account other than `account_id`.
- **Copyright:** public pages show our own summaries and link to the originals. Raw text stays private.
