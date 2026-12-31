# Audit — first deployment on AWS

Date: 2026-12-23. Scope: everything merged after `v1.0.0` to deploy, exercise and measure the
seven stacks in one AWS account (us-east-1, AWS Free plan), up to `main` at the merge of #17.

## 1. Gate results

Local run on this branch: ruff (lint and format), mypy `--strict` on `src/`, pytest, deptry and
pip-audit pass. CI ran every gate on each pull request, including the CDK synthesis with
cdk-nag. The `deploy` workflow deployed from `main` on a GitHub runner, which is a clean clone.

## 2. What the deployment measured

Every figure is in [`docs/eval_report.md`](../eval_report.md), section 15, rendered from
`docs/generated/api_benchmark.yaml`, `deployed_runs.yaml` and `kill_switch_test.yaml`. In short:

- The score API, at three memory sizes: latency, cold starts, billed duration and peak memory.
- The two daily batch runs: duration, memory and DynamoDB write units. Their snapshots and
  scores are identical to the laptop's.
- The drift job: it gives the laptop's values.
- The kill switch, tested on purpose: functions throttled, the API refused, then restored.
- The AWS cost to date, read in Cost Explorer before credits, with the per-unit costs derived
  from it in [`docs/cost.md`](../cost.md).

## 3. Findings fixed during the deployment

Each was found by deploying or exercising the system, not by the test suite.

- **Lambda memory ceiling.** New accounts reject functions above 3,008 MB, which rolled back the
  pipeline stack on its first deployment. The two pipeline functions now use 3,008 MB, and an
  infrastructure test keeps every function within that ceiling.
- **Container build context.** `.dockerignore` kept the Dockerfiles out of the context that CDK
  stages, so `cdk deploy` could not build the images. An infrastructure test now checks every
  staged image asset.
- **Promotion did not reach the readers.** The promotion Lambda did not write
  `models/approved/current/`, the prefix the daily pipeline and the replay consumer read. It now
  copies the model there, and the stacks and the Lambda share one constant.
- **Model package tags.** SageMaker refuses tags on model package versions, so registering a
  model failed. Versions now take their tags from the group.
- **Cost guards on a new account.** The stack needs billing access and Cost Explorer turned on
  by the root user. Turning on Cost Explorer also creates an anomaly monitor that blocks the
  stack's own. The runbook covers both.
- **Budget blind to credits.** On the Free plan, usage is paid from credits. A budget net of
  credits read US$0.0, so its alerts, the kill switch and the US$20 deny action could not fire.
  It now counts usage before credits. After the next deployment it read US$0.443 for December.
- **Operator scripts and `aws login`.** boto3 needs `botocore[crt]` to use an `aws login`
  session. The `dev` group adds it.
- **Development dependency advisories.** `pip-audit` began to report 30 advisories against
  `filelock` 4.2.9, a development dependency. It moved to 4.4.0.
- **Destroy stopped at the model registry.** The first tear-down (deploy workflow run
  52878806917, 2026-12-31 UTC) failed on `MuleTrace-Training`: SageMaker refuses to delete a
  model package group that still holds packages, and `muletrace-mule-risk/1` was registered.
  The package was backed up, found identical to the laptop's model, and deleted by hand; the
  second run (52879547783) destroyed all seven stacks. The training stack now has a custom
  resource that deletes the group's packages before the group, with tests; it has not run on AWS
  yet.

## 4. Open items

- **Bedrock.** The account refuses every model invocation ("Access to Bedrock models is not
  allowed for this account"), although the models are listed as available. Submitting the
  Bedrock use-case form on 2026-12-26 did not change it; an AWS Support case was opened on
  2026-12-30. The language-model copilots, their cost per case and the judge stay unmeasured
  until AWS lifts it.
- **SageMaker Spot training.** The quota is 0 and the increase request was closed without a
  change. The deployed model was trained on the laptop and registered with
  `--register-local`, and its package says so.
- **Schedules.** The daily run and the weekly drift job are disabled, so the account incurs no
  recurring compute. They were run on demand for the measurements.
- **Tear-down.** Done on 2026-12-31 (UTC) after the fix above. What is left in the account: the
  CDK bootstrap stack (its S3 asset bucket, 23 objects and 747,027 bytes, and its ECR repository,
  nine images and 2.53 GB), the GitHub OIDC stack, one 1,295-byte log group of the storage
  stack's auto-delete function, and a SageMaker lineage context. On 2026-12-31 the bucket's 23
  object versions, the repository's nine images and the log group were deleted, leaving the two
  stacks empty of billable storage. The tear-down also removed the budget, which lived in the cost
  guards stack, so a US$1 monthly budget on usage before credits (`muletrace-archive-guard`, e-mail
  alerts at 50% of actual spend and 100% of forecast) now watches the account; it read US$0.558
  for December when it was created. Cost Explorer is checked two days after the tear-down.

## 5. Final checklist (build guide, section 9), updated

| Item | Status |
|---|---|
| Copilot hallucination rate measured before and after the checker | **Partly**: template baseline only; Bedrock refuses invocations |
| Performance and cost measured, not estimated | **Mostly**: deployed latency, runs, kill switch and cost to date are measured. Per-unit costs are derived from measured usage. The copilot's cost is not measured |
| Deploy and destroy both work from a clean clone | **Deploy verified** from the workflow; **destroy verified** after one manual step, which the training stack now automates |
| Every public number traceable to `eval_report.md` | Done: the deployed measurements are in section 15. Its cost figures are not generated files, and `docs/cost.md` shows each step |

The other items are unchanged from the [week 5 audit](week-5.md).
