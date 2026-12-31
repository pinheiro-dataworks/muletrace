# Cost

What MuleTrace has cost so far, what it costs per unit of work, and what it costs when archived.
Every figure is labelled **measured**, **derived** (arithmetic on published prices, no deployed
measurement) or **not measured yet**. Prices are on-demand, us-east-1, from the AWS Price List
API offer files; their publication dates are given so they can be checked again.

## 1. Build cost to date

| Item | Cost | Status |
|---|---:|---|
| AWS (all services), 2026-11-27 to 2026-12-08 | US$0.44 | **Measured**: Cost Explorer, before credits (see below) |
| Kaggle, BCB open data, GitHub Actions | US$0 | **Measured**: public data and the free tier of a public repository |
| Laptop compute | not priced | Times and peak memory are in [`docs/performance.md`](performance.md) |

The AWS figure covers the account's whole life up to 2026-12-08: setup from 2026-11-27, the
deployment on 2026-12-02 and its exercise on 2026-12-03 (two daily runs, the drift job, the score
API benchmark and the kill-switch test; see [`docs/performance.md`](performance.md)). It was read
on 2026-12-08 from Cost Explorer (unblended cost, monthly, grouped by service, charge type
`Credit` excluded so that usage paid by credits shows), and December is still an estimate there.

| Service | November 2026 | December 2026 |
|---|---:|---:|
| DynamoDB | — | US$0.41 |
| ECR (container images) | US$0.00 | US$0.02 |
| Every other service (S3, Lambda, API Gateway, Step Functions, SQS, SNS, CloudWatch, X-Ray, KMS, CloudFormation, CloudShell, Budgets, tax) | US$0.00 | US$0.00 |
| **Total** | **US$0.00** | **US$0.43** |

The services add up to US$0.44 over the period; Cost Explorer rounds each cell. DynamoDB is
almost all of it, and it agrees with the write cost derived for the two daily runs in section 3a
(US$0.2113 + US$0.1958). The account is on the AWS Free plan, where usage is paid from credits:
`aws freetier get-account-plan-state` reported US$159.57 of credits left on 2026-12-07, out of
US$160 received (US$100 at sign-up and three activities of US$20 each). Bedrock has not been
called: the account's model invocations are refused ("Access to Bedrock models is not allowed
for this account").

The cost guards are in place before anything is deployed: a US$15 monthly budget with alerts at
50%, 80% (forecast) and 100%, the kill switch at 100%, a deny policy on the deployment role at
US$20, and daily cost-anomaly e-mails (`MuleTrace-CostGuards`, `MuleTrace-Monitoring`). The
budget counts usage before credits. Until 2026-12-07 it was net of credits, and on the Free plan
it read US$0.0 while the sign-up credits paid for the deployment, so no guard could have fired.

## 2. Prices used

| Service | Unit | Price (USD) | Offer file publication |
|---|---|---:|---|
| Lambda, arm64 | per request | 0.0000002 | 2026-11-11T22:30:04Z |
| Lambda, arm64 | per GB-second (first tier) | 0.0000133334 | 2026-11-11T22:30:04Z |
| API Gateway HTTP API | per request (first 300 million) | 0.000001 | 2026-11-12T21:59:20Z |
| DynamoDB on demand | per read request unit | 0.000000125 | 2026-11-11T15:36:12Z |
| DynamoDB on demand | per write request unit | 0.000000625 | 2026-11-11T15:36:12Z |
| Bedrock, Amazon Nova Lite | per 1,000 input / output tokens | 0.00006 / 0.00024 | 2026-11-11T01:30:37Z |
| Bedrock, Amazon Nova Micro | per 1,000 input / output tokens | 0.000035 / 0.00014 | 2026-11-11T01:30:37Z |
| Bedrock Guardrails, content filters (includes prompt attacks) | per 1,000 text units | 0.15 | 2026-11-11T01:30:37Z |
| Bedrock Guardrails, denied topics | per 1,000 text units | 0.15 | 2026-11-11T01:30:37Z |

A guardrail text unit is up to 1,000 characters, counted once per policy type that evaluates it.
The offer file also lists sensitive-information units at US$0 and at US$0.10 per 1,000 text
units; which line applies to the copilot's e-mail and phone filters will be read from the first
bill.

## 3. Cost per 1,000 scores

One score is one HTTP API request, one Lambda invocation (1,024 MB, arm64) and one DynamoDB
read. A stored feature vector is about 1 KB (median 932 bytes, maximum 1,046 bytes over 2,000
HI-Small accounts, **measured** with the serving code), so each eventually consistent read uses
half a read request unit.

| Part | Per 1,000 scores (USD) | Status |
|---|---:|---|
| HTTP API requests | 0.001 | **Derived** |
| Lambda requests | 0.0002 | **Derived** |
| DynamoDB reads (500 read request units) | 0.0000625 | **Derived** |
| Lambda compute, warm (11.6 ms mean billed duration) | 0.000155 | **Derived from a measured duration** |

So 1,000 warm scores cost about US$0.0014: US$0.0013 for requests and reads, plus US$0.0000133
for every billed millisecond at 1,024 MB. The mean billed duration of a warm invocation was
measured on the deployed function
([`docs/generated/api_benchmark.yaml`](generated/api_benchmark.yaml)). A cold invocation costs
far more: its billed duration includes initialisation and the model download, 1,775.8 ms on
average at 1,024 MB, so the compute alone would be US$0.024 per 1,000 if every request were
cold. With requests minutes apart, as in a demo, most invocations are cold.

The memory size changes only the compute part. Per 1,000 warm requests it is US$0.000117 at
512 MB (17.6 ms mean), US$0.000155 at 1,024 MB and US$0.000219 at 1,769 MB (9.5 ms mean); per
1,000 cold requests it is US$0.017, US$0.024 and US$0.031. 512 MB is the cheapest, and the
function peaks at 160 MB. The Lambda free tier is not counted.

## 3a. Cost per daily batch run

One run of the daily workflow builds a snapshot, writes one feature vector per account to
DynamoDB and scores the snapshot. Its billed Lambda time and the write capacity it consumed were
measured ([`docs/generated/deployed_runs.yaml`](generated/deployed_runs.yaml)); the cost is
derived from the prices in section 2.

| Run | Lambda (3,008 MB) | DynamoDB writes | Total | Status |
|---|---:|---:|---:|---|
| 6 September 2022 (274,997 vectors) | 366.0 billed s → US$0.0143 | 338,142 write units → US$0.2113 | US$0.23 | **Derived from measured usage** |
| 9 September 2022 (250,313 vectors) | 335.9 billed s → US$0.0132 | 313,240 write units → US$0.1958 | US$0.21 | **Derived from measured usage** |

The DynamoDB writes are about 94% of a run's cost: each vector takes 1.23 to 1.25 write units
on average, because some vectors are larger than 1 KB. Step Functions state transitions and S3
requests are not counted. With the schedule enabled every day, the batch path alone would come
to roughly US$6 to US$7 for 30 runs, inside the US$15 budget but its largest item; writing only
the vectors that changed since the previous day would be the first saving to measure.

## 4. Cost per copilot case

| Measure | Value | Status |
|---|---:|---|
| Template baseline | US$0 | **Measured**: no model call |
| Single-call and multi-agent copilots | — | **Not measured yet**: the AWS account refuses Bedrock model invocations (evaluation report, section 13) |
| Upper bound on model cost, multi-agent copilot on Nova Lite | US$0.0048 | **Derived**: a case stops at 20,000 tokens (`configs/copilot.yaml`); the bound assumes all of them were output tokens, the dearer kind |
| Release gate | US$0.01 per case on average | `configs/eval_thresholds.yaml` |

Guardrail charges come on top of the model cost and scale with the characters each policy
evaluates (section 2). The evaluation prices the units the guardrail trace reports
(`guardrail_prices` in `configs/copilot.yaml`) once Bedrock accepts invocations.

## 5. Archived cost

| State | Expected | Status |
|---|---:|---|
| After `make teardown` | US$0 per month | **Not verified yet**: Cost Explorer must be checked two days after the first teardown. Every stack deletes its resources, including the data bucket's objects; what remains by design is the CDK bootstrap stack (its staging bucket and container repository hold the deployment assets) and the GitHub OIDC role, which the runbook removes when the project is archived. |
| GitHub repository, release, static demo | US$0 | Public repository and GitHub Pages |
