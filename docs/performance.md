# Performance

Measure first, then optimise. Every number here was measured; nothing is estimated. Each CLI
command logs its own wall time and peak resident memory (`muletrace.perf`), which is where the
figures below come from.

## Machine

| | |
|---|---|
| CPU | AMD Ryzen 5 6600H (6 cores, 12 threads) |
| Memory | 15.2 GB |
| OS | Windows 11 |
| Python | 3.12.15, Polars 2.1.0 |

## Data pipeline (HI-Small and LI-Small together)

| Stage | Command | Wall time | Peak memory |
|---|---|---:|---:|
| Ingestion: CSV → validated Parquet, both datasets | `muletrace data prepare` | 13.4 s | 2,510 MiB |
| Pix layer, both datasets | `muletrace data simulate-pix` | 3.8 s | 1,657 MiB |
| Dataset profile | `muletrace data profile` | 1.2 s | 1,673 MiB |
| Rules baseline, 3 snapshots × 2 datasets | `muletrace models rules` | 5.2 s | 1,349 MiB |
| Feature build, HI-Small, 8 snapshots | `muletrace features build --datasets HI-Small` | 28.2 s | 2,495 MiB |
| Feature build, LI-Small, 8 snapshots | `muletrace features build --datasets LI-Small` | 37.2 s | 3,373 MiB |
| Backtest, LI-Small (4 folds × 4 models, search, 1,000-replicate bootstrap, report) | `muletrace models backtest --datasets LI-Small` | 834.2 s | 2,675 MiB |
| Transaction-level external check, both datasets | `muletrace models transaction-check` | 227.7 s | 2,853 MiB |
| Tracer evaluation, every accepted dispute of both datasets (70 traces) | `muletrace trace evaluate` | 8.7 s | 1,454 MiB |
| Label-delay sweep, HI-Small (5 delays × 3 folds × 2 models, rebuilding snapshots per delay) | `muletrace models delay-sweep` | 1,203.9 s | 4,367 MiB |

Measured on 2026-11-09 (UTC), warm file cache, one run each. Feature builds start from an
empty snapshot cache; the backtest reads cached snapshots. The HI-Small backtest was not timed
in a clean run (its first run was interrupted by a report-serialisation bug, since fixed), so
only LI-Small is listed. Training uses `num_threads: 6` throughout.

**Where the backtest time goes.** LightGBM fits are fast because negatives are subsampled to 20%
(a fold trains on up to about 270,000 rows instead of 1.3 million). The paired bootstrap was
timed separately on the HI-Small hold-out predictions: about 0.25 s per replicate for four models
and three snapshots, so roughly four minutes for 1,000 replicates. The tuned-rules grid evaluates
54 threshold combinations per fold and was not timed on its own.

**Storage** (decimal megabytes). The typed Parquet tables take 136.6 MB (HI-Small) and
188.6 MB (LI-Small) on disk, against 509.7 MB and 697.7 MB for the source CSV files
(transactions plus accounts). The Pix layer adds 20.4 MB and 27.7 MB. In memory, the
HI-Small transactions table is about 229 MB: identifiers are `UInt32`, currencies and formats are
enums, and only amounts stay `Float64` (see ADR-004).

## Scoring latency (local, in-process)

From `scripts/benchmark_scoring.py`, written to
[`docs/generated/serving_benchmark.yaml`](generated/serving_benchmark.yaml): the HI-Small model
scored 2,000 times against the 9 September snapshot through the same `ScoringService` the Lambda
uses, with an in-memory feature store.

| Measure | Value |
|---|---:|
| Model artefact size | 1.5 MB (1,496,302 bytes) |
| Artefact load time | 44.0 ms |
| Latency p50 / p95 / p99 | 5.6 / 6.3 / 7.2 ms |

This excludes the network, API Gateway, Lambda start-up and the DynamoDB read; the deployed
figures are in the next section.

## Deployed on AWS (us-east-1)

Measured on 2026-12-03 against the deployed stacks, with the HI-Small model trained locally by
`muletrace models train-final` and promoted through the model registry (package version 1).

### Score API

From `scripts/benchmark_api.py`, written to
[`docs/generated/api_benchmark.yaml`](generated/api_benchmark.yaml). For each memory size the
script forced 5 cold starts (by changing an environment variable) and then sent 200 warm
requests for accounts drawn from the 9 September snapshot, signed with SigV4 and paced under the
API's 5 requests-per-second throttle. All 615 requests returned 200. Server-side latency is API
Gateway's own `Latency` metric over the warm requests; billed duration, initialisation and peak
memory come from Lambda's `REPORT` lines.

| Memory | Warm API Gateway latency p50 / p95 / p99 | Warm billed duration p50 / p99 | Cold start: init / billed (p50) | Peak memory |
|---:|---:|---:|---:|---:|
| 512 MB | 45.7 / 59.3 / 63.0 ms | 16 / 27.1 ms | 671 / 2,552 ms | 160 MB |
| 1,024 MB (deployed) | 42.8 / 56.4 / 73.6 ms | 11 / 20.1 ms | 668 / 1,661 ms | 160 MB |
| 1,769 MB | 38.8 / 49.7 / 57.4 ms | 9 / 11 ms | 678 / 1,396 ms | 158 MB |

Seen from the client, a warm request took about 530 ms at the median at every memory size. That
figure is dominated by the distance between the laptop and us-east-1 and by a new TLS connection
per request (the script does not reuse connections), so it says little about the service; a
cold request took 2.1 s (1,769 MB) to 3.3 s (512 MB) at the median. A cold invocation also
downloads the 1.5 MB model from S3 and loads it, which is why its billed duration exceeds the
initialisation time. The function never used more than 160 MB, so 512 MB would serve the same
traffic for less compute (see [`docs/cost.md`](cost.md)) at about 3 ms more API Gateway latency
at the median; the deployed size is unchanged until that trade-off is decided.

The scoring image is 280,254,405 bytes as stored in ECR, and the CI container job reports
280 MB for the same build.

### Daily batch and drift

From `scripts/record_deployed_runs.py`, written to
[`docs/generated/deployed_runs.yaml`](generated/deployed_runs.yaml). Both Lambda steps run with
3,008 MB, the most a new account allows.

| Run | Wall time | BuildSnapshot: duration / peak memory | ScoreAndPublish: duration / peak memory | Feature vectors written |
|---|---:|---:|---:|---:|
| 6 September 2022 | 366.8 s | 8.3 s / 1,142 MB | 350.1 s / 773 MB | 274,997 |
| 9 September 2022 | 347.2 s | 52.1 s / 1,272 MB | 279.6 s / 667 MB | 250,313 |

ScoreAndPublish writes one feature vector per account to DynamoDB and then scores the snapshot;
how its time splits between the two was not measured. On 9 September, BuildSnapshot's
initialisation exceeded Lambda's 10-second limit and was retried inside the invocation, and the
step took 52.1 s; on 6 September its initialisation took 7.7 s and the step 8.3 s. Both runs
succeeded. Peak memory stayed under half of the 3,008 MB available.

**Parity.** The snapshots built in Lambda are identical to the laptop's cached snapshots for
both days (250,313 and 274,997 accounts, 47 columns), and the cloud scores match the local model
scoring the same snapshot: the largest raw-score difference over both days is 1.1 × 10⁻¹⁶ and
the calibrated probabilities are equal. The drift Lambda's report for 9 September against
6 September is
identical to the locally generated one (score PSI 0.0196, no alerts); it ran in 2.7 s with a
484 MB peak.

### Cost kill switch

From `scripts/exercise_kill_switch.py`, written to
[`docs/generated/kill_switch_test.yaml`](generated/kill_switch_test.yaml). A message published
to the kill-switch topic, as AWS Budgets would send, set the reserved concurrency of all six
functions to zero within 4.3 s; the score API then answered 503 and both schedules were
disabled. Invoking the function with `{"action": "restore"}` put every function's concurrency
back within 1.5 s, and the score API answered 200 again.

## Budgets

| Metric | Target | Status |
|---|---|---|
| Feature build, HI-Small, laptop | Under 10 minutes, under 8 GB RAM | **Met**: 28.2 s, 2,495 MiB |
| Score lookup, warm Lambda | p99 under 250 ms | **Met**: API Gateway latency p99 73.6 ms at the deployed 1,024 MB; billed duration p99 20.1 ms |
| Lambda image | Under 300 MB | **Met**: 280 MB (CI container job); 280,254,405 bytes in ECR |
| Copilot | p95 under 30 s and under US$0.01 per case | Measured in week 4 |
| Full eval run | Under US$1 | Measured in week 4 |
