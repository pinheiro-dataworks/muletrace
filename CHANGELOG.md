# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Every stack publishes the values the runbook needs as outputs (bucket, training role and
  image, model package group, score API endpoint, state machine, guardrail ID, kill switch).
- `scripts/start_training_job.py --register <job-name>` registers a completed training job for
  manual approval, with its validation average precision captured by a SageMaker metric
  definition.
- `scripts/start_training_job.py --register-local <model-dir>` registers a model trained by
  `muletrace models train-final` for manual approval, so the first approved model does not wait
  for a SageMaker Spot quota. The package description says it was trained locally.
- `scripts/benchmark_api.py` measures the deployed score API at several memory sizes: forced
  cold starts, warm requests signed with SigV4, API Gateway latency, and Lambda's billed
  duration, initialisation and peak memory. It restores the function's configuration at the end.
- `scripts/record_deployed_runs.py` records the deployed daily runs and drift job (durations,
  peak memory, DynamoDB write units, scoring image size) and checks their snapshots, scores and
  drift report against the laptop's.
- `scripts/exercise_kill_switch.py` triggers the deployed kill switch through its topic, checks
  that the score API is refused, restores it and records the timings.
- The AWS cost to date, read from Cost Explorer before credits, in `docs/cost.md` and the
  README: US$0.44 from 2026-11-27 to 2026-12-08, US$0.41 of it DynamoDB.
- `docs/eval_report.md` section 15, "The deployed system": the score API, daily runs, drift job,
  kill switch and cost, rendered from the generated measurement files, so every public number is
  in the evaluation report. `docs/audits/deployment.md` audits the first deployment.
- The copilot evaluation measures guardrail cost: Bedrock calls enable the guardrail trace, the
  runner prices the text units it reports with `guardrail_prices` from `configs/copilot.yaml`,
  and the report gives model and guardrail cost per case apart, the units per policy and any
  unit kind left unpriced. The cost gate uses their sum.
- First deployed measurements in `docs/performance.md`, `docs/cost.md` and the README: score
  API latency and cold starts per memory size, daily-run duration and cost, parity with the
  laptop, and the kill-switch test.

### Changed

- The evaluation report, README, cost report and deployment audit say why the language-model
  copilots are not measured: Bedrock refuses every invocation on the account (Error 002), the
  use-case form did not change it, and an AWS Support case is open.
- The README and the demo notes link the live case explorer on GitHub Pages.
- The Pix layer is published on Hugging Face as `PinheiroDataworks/muletrace-pix-layer`, and the
  case explorer is mirrored as the static Space `PinheiroDataworks/muletrace-case-explorer`; the
  README, data card and demo notes link them, and the runbook lists the upload steps.
- The `deploy` workflow targets one environment: it waits for approval on `production` and
  deploys every stack once, instead of deploying the same stacks to `dev` and then again to
  `production` in the same account. The OIDC deployment role trusts only `production`, and the
  bootstrap template drops its `DevSubject` parameter.
- The runbook's account setup matches the AWS Free plan: an IAM user with MFA instead of IAM
  Identity Center, Bedrock's automatic model access, the `evals` environment and its variables,
  and `aws login` for the command line.
- The runbook lists the service quotas a new account must raise before the first deployment
  (Lambda concurrent executions, SageMaker Spot training) and reads the guardrail ID from the
  `MuleTrace-Agents` outputs.
- The runbook asks the root user to enable billing access and Cost Explorer before the first
  deployment; without them the cost guards stack rolls back.
- The runbook removes the anomaly monitor that AWS creates with Cost Explorer, which would
  otherwise block the cost guards stack's own monitor.

### Fixed

- Destroying the training stack no longer stops at the model registry: SageMaker refuses to
  delete a model package group that still holds packages, so a custom resource now deletes the
  group's packages before CloudFormation deletes the group.
- The Pix-layer dataset card prints the simulator seed without thousands separators and
  declares one Hugging Face viewer config per table.
- The monthly budget counts usage before credits. Net of credits, it read US$0.0 on the AWS Free
  plan while the sign-up credits paid for the deployment, so its alerts, the kill switch and the
  US$20 deny action could not fire until the credits ran out.
- Registering a model no longer fails with "Tags are not supported in Model Package versions":
  a package version takes its tags from the model package group, which the training stack
  already tags.
- The operator scripts can use an `aws login` session: the `dev` group adds `botocore[crt]`,
  without which boto3 stops with `MissingDependencyException`.
- Promoting a model also copies it to `models/approved/current/`. The daily pipeline and the
  replay consumer read that prefix, which nothing wrote, so they would have failed to load a
  model after the first approval. The stacks and the promotion Lambda share the prefix constant.
- The daily pipeline's two Lambda functions use 3,008 MB instead of 6,144 MB: new AWS accounts
  reject larger functions, which rolled back `MuleTrace-Pipeline` on its first deployment. An
  infrastructure test keeps every function within that ceiling.
- `cdk deploy` can build the container images: `.dockerignore` now lets the Dockerfiles into
  the build context that CDK stages, and an infrastructure test checks every staged image asset.
- The OIDC bootstrap command no longer drops `EvalsSubject`, and its example subjects use
  GitHub's immutable claim format.
- The Pages workflow can check out the repository again: its job-level permissions now
  include `contents: read`.
- `filelock`, a development dependency of `pre-commit` and `pip-audit`, moves from 4.2.9 to
  4.4.0, which fixes the 30 advisories `pip-audit` reported against 4.2.9.

### Security

- CVE-2026-92786 in LightGBM 4.7.0, the latest release, is accepted until a fix ships. It
  needs a crafted model file, and the scorer loads only approved models from a private bucket.
  `pip-audit` ignores that one advisory; `docs/threat_model.md`, section 7, records the reasoning.

## [1.0.0] - 2026-11-14

Week 5: operations, documentation and release.

### Added
- Weekly drift job (PSI and KS in NumPy) with CloudWatch metrics and alarms, `muletrace monitor
  drift` for local runs, and drift results in the evaluation report.
- Cost kill switch triggered by AWS Budgets: throttles every function to zero and disables the
  schedules; a direct call restores them.
- Monitoring stack (drift Lambda, weekly schedule, alarms, kill switch); seven CDK stacks in all.
- Static case explorer: twelve cases precomputed by the production code (`muletrace demo build`),
  published to GitHub Pages by a workflow.
- Pix-layer publication bundle (`muletrace data export-pix-layer`) and its dataset card under
  CDLA-Sharing-1.0.
- Model card, threat model, cost report, ADR-012, week-5 audit, and a README rendered from the
  generated results.

### Changed
- `make all` trains the released model and refreshes every report.
- Every GitHub Action is pinned to a commit SHA; Trivy moves to v0.36.0.
- Container images install from requirements with SHA-256 hashes.
- The runbook covers drift response, retraining, rollback and the kill switch.

### Fixed
- The template baseline's summary pluralises counts and describes empty flows.
- The container workflow referenced a Trivy action tag that is no longer published.

## [0.3.0] - 2026-11-14

Week 4: investigation copilot and its evaluation.

### Added
- Case evidence and structured case files in which every claim cites its transfers, amounts,
  dates and accounts.
- Deterministic fact checker that rejects drafts with unknown or mismatched facts, unknown
  typologies, actions or policies, recommendations to release funds, or contact details.
- Sourced policy library (eight entries) with topic lookup.
- Model-free template baseline, a single-call baseline and a three-agent copilot (evidence,
  typology, report) on the Bedrock Converse API with tool use, token budget and tool-round cap.
- Copilot Lambda and a Bedrock guardrail (prompt attacks, contact details in outputs, releasing
  funds as a denied topic) in a new agents stack; optional OIDC role for evaluations.
- 150-case HI-Small gold set built from AMLworld's patterns file, copilot metrics, checker
  perturbation tests, a prompt-injection suite, a release gate and an evaluation workflow.
- Binary LLM judge with calibration against human labels (labels pending).
- `muletrace copilot gold` and `muletrace copilot eval`; copilot section in the evaluation
  report; ADR-011; week-4 audit.

### Changed
- PyYAML is a runtime dependency (the copilot reads its policy library in the Lambda).

### Security
- tornado upgraded to 6.6.1 (CVE-2026-126347), through the notebooks group.

## [0.2.0] - 2026-11-13

Week 3: production path on AWS.

### Added
- MED-inspired fund-flow tracer with known-answer and conservation tests, and its evaluation
  against AMLworld's laundering labels.
- Scoring Lambda (arm64 image) reading precomputed features from DynamoDB with a lossless
  encoding, capped display probabilities and SHAP reason codes; batch/online parity test.
- Model loading from S3 at cold start and approval-driven promotion from the model registry.
- SageMaker Spot training job and model-package registration (`PendingManualApproval`), running
  the same final-training function as `muletrace models train-final`.
- Daily scoring workflow (Step Functions: build snapshot, score and publish) and SQS replay of
  transfers.
- CDK stacks for storage, serving, training, pipeline and cost guards, checked by cdk-nag in CI;
  OIDC deployment workflow with manual approval; container build, size and vulnerability scan.
- Runbook, GitHub OIDC bootstrap template, ADR-009 and ADR-010, week-3 audit.

### Changed
- The CLI is split into one module per command group.

### Fixed
- The promotion Lambda no longer imports LightGBM through the artefact module.

## [0.1.0] - 2026-11-09

Week 2: features, models and honest validation.

### Added
- Point-in-time account features (flows over 24 h, 72 h and 7 days, forwarding speed,
  structuring signals, inflow mix) and graph features (degrees, PageRank, sender aggregates,
  neighbour labels confirmed before the as-of time), cached per configuration hash.
- LightGBM training with negative subsampling, a six-point search chosen on the first fold,
  isotonic calibration and a portable model artefact.
- Rolling-origin backtest of the model ladder (hand-set rules, tuned rules, behaviour-only
  LightGBM, LightGBM with graph features) with paired bootstrap intervals, expected-cost curves,
  calibration diagnostics, error slices and SHAP reason codes.
- Label-delay sensitivity sweep and a reproduction of AMLworld's transaction-level task.
- Error-analysis notebook.
- Documents rendered from generated results (`muletrace docs render`), with a test that fails
  when a published number drifts from its source.
- ADR-007 (graph features) and ADR-008 (experiment tracking).

### Fixed
- Transaction-level pair features used a string key whose rolling groups came back in a
  different order; a row-alignment guard caught it before any result was published.

## [0.0.1] - 2026-11-09

Week 1: foundation, data and the business case.

### Added
- Project scaffold: packaging with uv, ruff, mypy (strict), pytest, pre-commit.
- Commit-message hook and CI scan that reject AI attribution trailers.
- CI workflow: lint, types, tests with coverage floor, complexity, dead code, dependency,
  security and secret scanning.
- Business case, decision map and ADRs 001–006.
- AMLworld ingestion with stable transaction and account identifiers, inferred exchange rates,
  pattern linking, pandera contracts and a SHA-256 manifest; CDLA-Sharing-1.0 licence text.
- Mule target with delayed confirmation.
- Pix-layer simulator v0 calibrated to BCB open-data aggregates.
- Data card and generated dataset profile.
- Point-in-time snapshot builder with look-ahead and label-delay property tests.
- Alert-budget decision metrics and the rules baseline on the temporal hold-out.
- Exploratory notebook and its tested analysis helpers.
- In-process measurement of wall time and peak memory; performance log; week-1 audit.
