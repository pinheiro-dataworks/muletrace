# Runbook

How to stand MuleTrace up in an AWS account, operate it and tear it down. Everything here needs
the account owner's credentials; nothing in this repository has been deployed by CI on its own.

## 1. One-time account setup (owner, about two hours)

1. **Account plan.** MuleTrace runs on the AWS Free plan: every service it uses is on the
   Free plan's list, and usage is paid from the sign-up credits. After sign-up, check that the
   console shows the Free plan. Do not join AWS Organizations or set up AWS Control Tower: either
   one moves the account to the Paid plan. Region: **us-east-1** for everything.
2. **Secure the root user** with MFA, then stop using it. Create an IAM user for daily work with
   console access, the `AdministratorAccess` policy and MFA. IAM Identity Center is not available
   to accounts created with the new sign-up experience, so this project does not rely on it.
3. **Bedrock models.** Amazon Bedrock now grants access to its serverless models automatically;
   the former Model access page no longer exists. Open the Bedrock playground once and check that
   Amazon Nova Lite and Nova Micro answer. MuleTrace's roles can invoke only those two models.
4. **CDK bootstrap**, once, from CloudShell: `npx aws-cdk@2 bootstrap aws://<account-id>/us-east-1`.
5. **GitHub OIDC role.** Read the subject prefix GitHub uses for this repository:

   ```bash
   gh api repos/<owner>/<repo>/actions/oidc/customization/sub --jq .sub_claim_prefix
   ```

   Repositories created after 15 July 2026 use GitHub's immutable format, which includes the owner
   and repository IDs (`repo:<owner>@<owner-id>/<repo>@<repo-id>`). Each subject is that prefix
   followed by `:environment:<name>`. Deploy `infra/bootstrap/github-oidc-role.yaml` with the
   command in its header, from CloudShell. Set `EvalsSubject` only if the Bedrock evaluation will
   run from GitHub. Pull requests and forks must never match a subject.
6. **GitHub environments.** Create `production` and require a reviewer on it; create `evals` too
   if step 5 created the evaluation role. Set the repository variables `AWS_DEPLOY_ROLE_ARN` and
   `ALERT_EMAIL`; for the evaluation, also `AWS_EVAL_ROLE_ARN` (both role ARNs are outputs of the
   step 5 stack) and, after the first deployment, `BEDROCK_GUARDRAIL_ID`
   (output `GuardrailId` of `MuleTrace-Agents`).
7. **Command line on the laptop.** Install AWS CLI 2.32 or later, run `aws login` (it signs in
   with the IAM user's console credentials, no access keys) and check the identity with
   `aws sts get-caller-identity`. If the browser shows "400 Bad Request", use
   `aws login --remote` in a private window and paste the verification code back into the
   terminal. The project's scripts use the same session through boto3, which needs
   `botocore[crt]` for it; the `dev` group installs it (`make install`). The CDK needs Node.js;
   the container images need Docker.
8. **Budgets and anomaly detection** are part of the `MuleTrace-CostGuards` stack (US$15 alerts,
   US$20 deny action, daily anomaly e-mails). The budget counts usage before credits, so on the
   Free plan it tracks the credits being spent. Its budget action restricts the deployment role, so
   deploy step 5 first. Confirm the SNS and budget e-mails after the first deployment.
   The stack's cost anomaly monitor calls Cost Explorer, which a new account does not allow
   until the root user, once: opens **Account → IAM user and role access to Billing
   information** and activates it, then opens **Billing and Cost Management → Cost Explorer**.
   Without both, `MuleTrace-CostGuards` fails with "User not enabled for cost explorer access"
   and rolls back, and none of the cost guards exist.
   Enabling Cost Explorer makes AWS create `Default-Services-Monitor` (a service monitor with a
   daily e-mail at US$100 and 40% impact). An account may hold only one service monitor, so the
   stack's own monitor then fails with "Limit exceeded on dimensional spend monitor creation".
   Delete the default subscription and monitor before deploying:

   ```bash
   aws ce get-anomaly-subscriptions --query "AnomalySubscriptions[].SubscriptionArn"
   aws ce delete-anomaly-subscription --subscription-arn <arn>
   aws ce get-anomaly-monitors --query "AnomalyMonitors[].MonitorArn"
   aws ce delete-anomaly-monitor --monitor-arn <arn>
   ```
9. **Service quotas.** New accounts start below the default quotas, and requesting an increase
   is free. Request both in Service Quotas (us-east-1) before the first deployment:
   - Lambda **Concurrent executions** (`L-B99A9384`): a new account may start at 10. MuleTrace
     reserves 9 (scorer 5, copilot 2, daily pipeline 1, drift check 1), and Lambda keeps at least
     10 unreserved, so the stacks need 19 or more; request the default, 1,000. Below that,
     `MuleTrace-Serving` fails with "decreases account's UnreservedConcurrentExecution below its
     minimum value of [10]" and rolls back.
   - SageMaker **ml.m5.xlarge for spot training job usage** (`L-4CEE6BA6`): starts at 0; request
     1 or more. Only the training job needs it.

   Check the requests with
   `aws service-quotas list-requested-service-quota-change-history --service-code <lambda|sagemaker>`.

## 2. Deploy

From GitHub: run the `deploy` workflow with `action: deploy` from `main`. It waits for a
reviewer's approval on `production`, then deploys every stack once. MuleTrace has a single AWS
environment; a second one would need its own account. From a laptop with an AWS profile:

```bash
make synth                                  # stack assertions, cdk-nag and cdk synth
make deploy ALERT_EMAIL=you@example.com     # all stacks
```

Every value the next steps need is a stack output. List them all with:

```bash
aws cloudformation describe-stacks \
    --query "Stacks[?starts_with(StackName,'MuleTrace-')].Outputs[]" --output table
```

| Output | Stack | Used for |
|---|---|---|
| `DataBucketName` | Storage | data upload, training (`<data-bucket>`) |
| `TrainingRoleArn`, `TrainingImageUri` | Training | `start_training_job.py` |
| `ModelPackageGroupName` | Training | approving a model |
| `ScoreApiEndpoint` | Serving | scoring requests |
| `ReplayQueueUrl` | Serving | `replay_transfers.py` |
| `DailyScoringStateMachineArn` | Pipeline | starting the daily run by hand |
| `GuardrailId` | Agents | the `BEDROCK_GUARDRAIL_ID` variable |
| `KillSwitchTopicArn`, `KillSwitchFunctionName` | Monitoring | testing and restoring the kill switch |

Then load data and a first model:

```bash
aws s3 sync data/processed/HI-Small s3://<DataBucketName>/processed/HI-Small --exclude "pix_layer/*"
uv run python scripts/start_training_job.py --bucket <DataBucketName> \
    --role-arn <TrainingRoleArn> --image-uri <TrainingImageUri>
uv run python scripts/start_training_job.py --register <job-name>   # once the job has completed
```

Registration records the job name and its validation average precision on the package, which
waits as `PendingManualApproval`. While SageMaker Spot training is still waiting for its quota,
register the model that `muletrace models train-final` wrote locally instead; its package says
it was trained locally and carries the artefact's own metadata:

```bash
uv run python scripts/start_training_job.py --register-local artifacts/models/HI-Small \
    --bucket <DataBucketName> --image-uri <TrainingImageUri>
```

Approve the package in SageMaker Studio or with `aws sagemaker update-model-package`. Approval
triggers the promotion Lambda, which publishes the artefact under `models/approved/<version>/`,
points the scorer at it, and copies it to `models/approved/current/`, which the daily pipeline
and the replay consumer read.

## 3. Operate

- **Daily scoring**: the schedule is created **disabled** because AMLworld has fixed dates. Start
  an execution by hand with `{"dataset": "HI-Small", "as_of": "2022-09-09"}`, or enable the
  schedule after changing its input.
- **Score an account**: `GET /score/{account_id}?as_of=YYYY-MM-DD` on the HTTP API, signed with
  SigV4 (the route uses IAM authorisation).
- **Replay transfers**: `uv run python scripts/replay_transfers.py --queue-url <url> --start ...
  --end ...`; alerts appear in the replay consumer's logs.
- **Roll back a model**: in the model registry, set the bad version to `Rejected`, then move the
  previous version to `PendingManualApproval` and back to `Approved`. The approval event
  re-runs the promotion Lambda, which points the scorer at that version's artefact (every
  promoted version stays under `models/approved/<version>/`) and rewrites
  `models/approved/current/`. The next cold start of each function serves it.
- **Draft a case file**: invoke the `MuleTrace-Agents` copilot Lambda with a `CaseEvidence` JSON
  document. The answer says whether the draft was delivered and, if not, which fact-checker rules
  rejected it. Only an analyst acts on a case.
- **Measure deployed performance**: record cold start, warm p50 and p99, and cost per 1,000 scores
  in `docs/performance.md` after the first deployment, and choose the Lambda memory size with a
  short benchmark at 512, 1,024 and 1,769 MB.

## 4. Monitor drift, retrain, roll back

The `MuleTrace-Monitoring` stack runs a drift check that compares a scored day with the
reference day in `configs/monitoring.yaml` (PSI and KS on the score and five features). Its
weekly schedule is created **disabled**, like the daily workflow; invoke the drift Lambda by hand
with `{"current_day": "2022-09-09"}` after a daily run. The full report is written to
`monitoring/drift/<dataset>/<day>.json`; two CloudWatch alarms (`ScorePSI` and `MaxFeaturePSI`
above 0.25) notify the monitoring topic. Run the same check locally with
`uv run muletrace monitor drift --days 2022-09-07 2022-09-08 2022-09-09`.

When an alarm fires:

1. Read the stored report: which column moved, and by how much. Features listed as
   `report_only` (account age, which grows with the calendar by construction) never alarm.
2. Check the input first. A drift caused by a broken upstream job (empty snapshot, missing
   accounts, a changed currency table) is fixed upstream, not by retraining.
3. If the population really changed, **retrain**: run the training job on the latest labelled
   snapshots (`scripts/start_training_job.py`), register the package, and compare its
   validation metrics with the current model's before approving. Approval promotes it.
4. If the new model performs worse in its first days, **roll back** as described in section 3.

## 5. Kill switch

When the monthly budget (US$15) is reached, AWS Budgets publishes to the kill-switch topic and
the kill-switch Lambda sets the reserved concurrency of every MuleTrace function to zero and
disables both schedules. Nothing is deleted. At US$20 the budget action also denies the
deployment role any new billable resource.

- **Test it on purpose** once after the first deployment: publish any message to the
  `KillSwitch` topic (`aws sns publish --topic-arn <KillSwitchTopicArn> --message test`), then
  check that the scorer answers with a throttling error and that both schedules are disabled.
- **Restore**: invoke the kill-switch Lambda (`KillSwitchFunctionName`) directly with
  `{"action": "restore"}`; it puts every function's normal concurrency back. Schedules stay
  disabled until a person enables them.

## 6. Tear down

```bash
make teardown        # or the deploy workflow with action: destroy
```

The data bucket empties itself on deletion, and the training stack deletes the registered model
packages before the model registry (SageMaker refuses to delete a group that still holds
packages). The registered artefact is the one in `artifacts/models/` and the GitHub release.

What stays: the CDK bootstrap stack, whose S3 bucket and ECR repository keep every asset and
image ever deployed (billed as storage), and the GitHub OIDC stack. Both are needed to deploy
again from the workflow. To archive at no recurring cost, empty the bucket and delete the
repository's images (`cdk deploy` uploads them again), or delete both stacks. Two days later,
check Cost Explorer for any remaining spend.

## 7. Publish to Hugging Face

The Pix layer and the case explorer have public copies on Hugging Face, under the
`PinheiroDataworks` account. To publish a new version, sign in once with `hf auth login`, then:

```bash
uv run muletrace data export-pix-layer   # rebuilds artifacts/publish/pix-layer with its card
uvx --from huggingface_hub hf upload PinheiroDataworks/muletrace-pix-layer \
    artifacts/publish/pix-layer . --repo-type dataset --commit-message "<what changed>"
```

The dataset card is `docs/pix_layer_dataset_card.md`, so edit its template and run
`uv run muletrace docs render` before exporting. The Space
`PinheiroDataworks/muletrace-case-explorer` is a static Space: `index.html`, `app.js`,
`style.css` and `cases.json` from `demo/`, `LICENSE` (Apache-2.0), the CDLA-Sharing-1.0 text as
`LICENSE-DATA`, and a `README.md` whose front matter sets `sdk: static`. After
`muletrace demo build` changes the cases, upload the four demo files with `--repo-type space`.
