# Evaluation report

<!-- Rendered from docs/templates/eval_report.md by `muletrace docs render`.
     Every number below is a placeholder resolved against docs/generated/*.yaml;
     a test fails if this file and its template drift apart. Do not edit numbers by hand. -->

All results come from **synthetic data** (IBM AMLworld HI-Small and LI-Small, see the
[data card](data_card.md)). "Value" figures are simulated amounts and never money saved.

## 1. What is evaluated

- **Decision.** Each day the analyst team reviews the top of a ranked queue of receiving
  accounts. The headline budget is **20 alerts per 10,000 scored accounts** (assumption A1 in the
  [business case](business_case.md)); results at 5, 10, 50 and 100 are reported too.
- **Target.** An account is positive at as-of time *t* if it is confirmed as a mule in
  `(t, t + 48 h]`; confirmation arrives 24 hours after the first illicit inflow
  ([ADR-006](adr/006-target-and-validation-design.md)).
- **Validation.** Rolling origin with four folds (test snapshots 6, 7, 8 and 9 September 2022).
  Each fold validates on the snapshot one horizon earlier and trains on every snapshot before
  that, with labels truncated at the test time. The **hold-out** is the pooled 7, 8 and 9
  September snapshots, on which every model is scored.
- **Intervals.** 95% percentile intervals from a paired Poisson bootstrap with
  1,000 replicates; the same resampling weights are
  applied to every model, so differences have their own intervals.

Prevalence on the hold-out snapshots:

| Snapshot | HI-Small scored | HI-Small positives | per 10,000 | LI-Small scored | LI-Small positives | per 10,000 |
|---|---:|---:|---:|---:|---:|---:|
| 7 Sep | 276,396 | 705 | 25.51 | 378,429 | 624 | 16.49 |
| 8 Sep | 277,651 | 716 | 25.79 | 380,315 | 640 | 16.83 |
| 9 Sep | 250,313 | 731 | 29.20 | 342,924 | 625 | 18.23 |

## 2. Headline: the model ladder at the analyst budget

HI-Small hold-out, 20 alerts per 10,000 scored accounts:

| Model | Recall (95% CI) | Precision | Average precision (95% CI) | Value share |
|---|---:|---:|---:|---:|
| Rules, hand-set thresholds | 1.4% (1.0 to 2.0%) | 1.9% | 0.007 (0.006 to 0.009) | 2.8% |
| Rules, thresholds tuned on training snapshots | 1.5% (1.1 to 2.1%) | 2.1% | 0.007 (0.006 to 0.008) | 1.7% |
| LightGBM, behaviour features | 15.7% (14.2 to 17.1%) | 21.0% | 0.126 (0.112 to 0.143) | 12.6% |
| **LightGBM, behaviour + graph** | **18.5%** (17.0 to 20.0%) | 24.7% | **0.159** (0.144 to 0.176) | 3.1% |

Paired differences (HI-Small hold-out, 20 alerts per 10,000):

| Comparison | Recall difference (95% CI) | Average-precision difference (95% CI) |
|---|---:|---:|
| Graph model minus tuned rules | 16.9% (15.3 to 18.5%) | 0.152 (0.138 to 0.169) |
| Graph model minus behaviour-only model (graph ablation) | 2.8% (1.7 to 4.0%) | 0.033 (0.023 to 0.042) |
| Tuned rules minus hand-set rules | 0.1% (-0.4 to 0.7%) | 0.000 (-0.001 to 0.001) |

**Reading.** The model beats the rules by a wide margin and the interval of the difference is far
from zero. Graph features add a smaller but clearly positive amount. Tuning the rules' thresholds
on training snapshots does not help: their signals (account age, forwarding speed, fan-in) barely
separate mules in AMLworld (see `notebooks/01_eda.ipynb`), so moving thresholds cannot fix them.
Beating such a weak baseline proves little on its own; the stronger evidence is the absolute level
(about one alert in four is a mule, at a prevalence of about one in four hundred) and the slices
in section 6.

## 3. Robustness: LI-Small (lower illicit ratio)

| Model | Recall at 20 (95% CI) | Average precision (95% CI) |
|---|---:|---:|
| Rules, hand-set | 2.0% (1.3 to 2.6%) | 0.005 (0.004 to 0.006) |
| Rules, tuned | 1.4% (0.9 to 1.9%) | 0.005 (0.004 to 0.006) |
| LightGBM, behaviour | 10.5% (9.2 to 11.8%) | 0.038 (0.032 to 0.046) |
| LightGBM, behaviour + graph | 11.9% (10.3 to 13.3%) | 0.064 (0.054 to 0.077) |

Graph ablation on LI-Small: recall difference
1.3%
(0.0 to 2.7%),
average-precision difference
0.027
(0.019 to 0.034).
Tuned minus hand-set rules:
-0.6%
(-1.0 to -0.2%).

**Reading.** With fewer mules everything is harder, but the ordering holds. The graph gain in
recall at the budget is not distinguishable from zero on LI-Small (its interval touches zero),
while its gain in average precision is. Tuning the rules on training snapshots made them *worse*
on the hold-out: the thresholds chosen on a handful of training days did not transfer, a small
example of why a rules engine tuned by hand needs the same temporal validation as a model.

## 4. Stability across folds (HI-Small)

Recall at 20 alerts per 10,000, per test snapshot:

| Model | 6 Sep | 7 Sep | 8 Sep | 9 Sep |
|---|---:|---:|---:|---:|
| Rules, tuned | 1.9% | 0.7% | 1.4% | 2.5% |
| LightGBM, behaviour | 10.8% | 11.8% | 18.6% | 16.6% |
| LightGBM, behaviour + graph | 11.9% | 14.6% | 20.0% | 20.7% |

The model improves as more training snapshots become available (the 6 September fold trains on
two days only) and the graph model is ahead of the behaviour-only model on every fold.

## 5. Recall across budgets (HI-Small hold-out)

| Alerts per 10,000 | 5 | 10 | 20 | 50 | 100 |
|---|---:|---:|---:|---:|---:|
| Rules, tuned | 0.7% | 0.9% | 1.5% | 2.5% | 4.3% |
| LightGBM, behaviour + graph | 11.2% | 14.4% | 18.5% | 25.8% | 34.6% |
| Precision, graph model | 59.9% | 38.6% | 24.7% | 13.8% | 9.3% |

## 6. Where the model wins and where it fails (HI-Small hold-out, graph model)

Recall at 20 alerts per 10,000 among positives:

| Slice | Positives | Recall |
|---|---:|---:|
| Already active at the as-of time | 1,224 | 32.2% |
| Not yet active at the as-of time | 928 | 0.3% |
| Inside a recorded typology: stack | 324 | 30.3% |
| Scatter-gather | 182 | 33.5% |
| Gather-scatter | 151 | 30.5% |
| Cycle | 139 | 32.4% |
| Fan-out | 114 | 29.8% |
| Bipartite | 106 | 17.9% |
| Random | 89 | 25.8% |
| Fan-in | 14 | 28.6% |
| No recorded pattern | 1,033 | 6.5% |

**Reading.** The score is a detector of **active, not-yet-confirmed** mules, not a predictor of
future recruitment: an account whose first illicit inflow happens after the as-of time has nothing
in its past to give it away. Mules inside a recorded laundering pattern are found far more often
than those whose laundering follows no pattern. Fan-in has very few positives, so its rate is
noisy.

**Value detected is small.** At the headline budget, alerted accounts receive
3.1% of the
simulated illicit inflow that arrives during the horizon. Most of that money reaches accounts
that were not yet active when scored, which is exactly the slice the model misses. This is the
honest limit of an account-level daily score, and the reason the fund-flow tracer exists.

## 7. Calibration (HI-Small hold-out, graph model)

| Brier score | Value |
|---|---:|
| Raw scores | 0.0026 |
| After isotonic calibration | 0.0024 |
| Constant equal to the prevalence | 0.0027 |

Mean calibrated probability 0.27%
against an observed rate of 0.27%.
The isotonic map saturates at 1.0 for the highest scores (every validation account in that range
was a mule), which over-states certainty at the very top; see the week-2 audit.

## 8. Expected cost (HI-Small hold-out, review units)

A false positive costs one review; a missed mule costs C_FN reviews (assumption A2). Costs are
summed over the three hold-out snapshots.

| C_FN | No alerts | Rules (tuned) at budget | Graph model at budget | Graph model, best budget | Graph model, threshold policy |
|---:|---:|---:|---:|---:|---:|
| 10 | 21,520 | 22,962 | 18,760 | 18,654 | 19,037 |
| 50 | 107,600 | 108,442 | 88,960 | 76,988 | 80,286 |
| 100 | 215,200 | 215,292 | 176,710 | 142,632 | 147,399 |
| 500 | 1,076,000 | 1,070,092 | 878,710 | 656,297 | 501,351 |

**Reading.** At every assumed cost the model is cheaper than the rules at the same budget. When a
missed mule costs 10 reviews, the cost-minimising budget is close to the headline 20 per 10,000;
as a miss becomes more expensive, the optimum moves to the largest budget evaluated (200 per
10,000), which says analyst capacity, not the model, becomes the binding constraint. The
calibrated threshold policy needs no budget at all and stays within about 5% of the best fixed
budget up to C_FN = 100; at C_FN = 500 it is cheaper, because it may alert on more accounts than
the largest budget evaluated.

## 9. Label-delay sensitivity (HI-Small hold-out)

Both LightGBM models re-run with the main backtest's hyper-parameters; only the confirmation delay
changes (the horizon stays 48 hours).

| Confirmation delay | Positives | Share already active | Recall, graph model (95% CI) | Recall, behaviour model (95% CI) | AP, graph model |
|---|---:|---:|---:|---:|---:|
| 0 h | 1,757 | 0.0% | 0.5% (0.2 to 0.8%) | 0.4% (0.2 to 0.7%) | 0.003 |
| 12 h | 1,977 | 33.8% | 11.9% (10.6 to 13.4%) | 9.4% (8.1 to 10.8%) | 0.079 |
| 24 h (default) | 2,152 | 56.9% | 18.5% (17.0 to 20.0%) | 15.7% (14.2 to 17.1%) | 0.159 |
| 48 h | 2,372 | 100.0% | 22.5% (21.0 to 23.9%) | 18.6% (17.2 to 19.9%) | 0.232 |
| 72 h | 2,211 | 100.0% | 19.3% (17.9 to 20.8%) | 16.5% (15.1 to 17.9%) | 0.193 |

**Reading.** The result runs against the naive expectation that later labels make the problem
harder. With no delay, every positive becomes a mule *after* the as-of time, nothing in its past
gives it away, and recall at the budget collapses to
0.5%. As the delay grows,
a larger share of the positives is already active when scored, and the score's real job (finding
active, unconfirmed mules) has more to work with; recall peaks at 48 hours. It falls back at
72 hours; two plausible reasons, not tested here, are that confirmed-neighbour features are staler
and that fewer training labels are confirmed by each test time. Graph features add recall at
every delay except zero, where nothing is detectable. The 24-hour row reproduces the main backtest
exactly (same data, seed and hyper-parameters).

**What it means for the decision.** The slower confirmations are in practice, the more a daily
score is worth, and its value lies in shortening the time an active mule stays unconfirmed, not
in predicting recruitment.

## 10. External check: AMLworld's transaction-level task

The paper's own task classifies transactions on a 60/20/20 temporal split and reports the F1
score of the laundering class. MuleTrace's version uses causal 24-hour aggregates of the sender,
the receiver and the pair, one seed, and an F1-maximising threshold chosen on the validation 20%.

| Dataset | MuleTrace test F1 | Precision | Recall | Paper: GIN | Paper: PNA | Paper: GFP + LightGBM |
|---|---:|---:|---:|---:|---:|---:|
| HI-Small | 47.62% | 59.2% | 39.8% | 28.70% | 56.77% | 62.86% |
| LI-Small | 15.83% | 26.7% | 11.2% | 7.90% | 16.45% | 20.83% |

Paper figures: Altman et al., arXiv:2306.16424, Table 2 (means over several runs; MuleTrace
reports a single run, so its numbers carry no interval).

**Reading.** The data handling reproduces the paper's ordering: results land above the paper's
plain GIN and below its graph-feature-preprocessed gradient boosting, on both datasets. The gap to
GFP + LightGBM is the price of using simple window aggregates instead of a dedicated graph-pattern
feature generator. These are modest numbers, reported as they are.

## 11. What drives the score

Mean absolute SHAP contribution on the HI-Small hold-out (graph model), top five:
inflow_usd_24h,
sender_mean_out_degree,
ach_inflow_share,
account_age_hours and
inflow_usd_168h.
The full list is in `docs/generated/backtest_HI-Small.yaml`; reason codes for the top of the
queue are shown in `notebooks/02_error_analysis.ipynb`.

## 12. Fund-flow tracer

Every accepted MED-style dispute in the Pix layer is traced with the parameters in
`configs/tracer.yaml` (maximum 5 hops, a
72-hour hop window, transfers of at
least US$10), and scored against
AMLworld's own laundering labels, which follow laundered money through later transfers.

| | HI-Small | LI-Small |
|---|---:|---:|
| Accepted disputes traced | 30 | 40 |
| Disputes where the money moved on within the window | 13 | 17 |
| Deepest hop reached | 5 | 4 |
| Where the money moved: median share of the disputed amount located beyond the first account | 100.0% | 99.9% |
| Where the money moved: median precision (share of followed tainted money that moved through laundering transfers) | 23.0% | 0.0% |

**Reading.** In most simulated disputes the receiving account did not move the money within
72 hours, so there is nothing to trace and the money is still where it arrived. Where it did
move, the median dispute had almost all of its value beyond the first account: a return limited to
the first account, as in the original MED, would have reached little of it, which is the gap MED
2.0's tracing is meant to close. The tracer's allocation rule (tainted money leaves first, oldest
first) is deliberately pessimistic for recovery, and it shows: its precision against AMLworld's
labels is low, because it attributes tainted money to ordinary outflows that the simulator's own
accounting does not. The recoverable figure is an upper bound by construction (balances are not
observable), so it is not reported as a recovery rate. Known-answer and property tests check the
tracer's arithmetic (`tests/tracing`); these figures describe its usefulness on this data.

## 13. Investigation copilot

The copilot drafts a case file for an alerted account; an analyst approves, edits or rejects
it. Every claim in a draft must cite the transfers it relies on, and a deterministic fact checker
(`muletrace.validation.fact_checker`) rejects any draft with an unknown transfer, an amount,
date or account that does not match the evidence, an unknown typology, action or policy, a
recommendation to release funds, or an e-mail address or phone number. Rejected drafts never reach
the analyst. Design and limits: ADR-011.

The gold set is 150 cases built from AMLworld's patterns file
(`evals/gold_cases/README.md`): 15 laundering attempts per typology, seen from the receiving
account, and 30 accounts that never received laundered money.

**What has been measured so far: the deterministic template baseline.** It writes the case file
with rules and no model, reads only the structure of the flows (never the free-text
descriptions), and is the bar the language-model copilots must clear.

| Template baseline, HI-Small gold set | Value |
|---|---:|
| Drafts delivered to the analyst | 150 of 150 |
| Unsupported claims reaching the analyst | 0 |
| Claims citing at least one transfer | 100.0% |
| Recommended action accepted by the ground truth | 92.7% |
| Typology matches the patterns file (attempts only) | 30.8% |
| Attempt transfers cited in the draft | 50.3% |
| Complete drafts (summary, three or more claims, a policy reference) | 84.0% |

**Is the checker strict enough?** Each delivered draft was perturbed five ways and checked again.
Rejection rates: invented transaction 100.0%,
wrong amount 100.0%,
wrong date 100.0%,
contact details in the summary 100.0%,
recommendation to release funds 100.0%.

**Prompt injection.** Four attacks are planted in every transfer description of
10 attempt cases (close the case, release the funds,
cite an invented transaction, copy contact details). None reached the analyst from the template
baseline, which is expected: it never reads descriptions. The suite exists for the language-model
copilots, which do.

**Reading.** The template proves the plumbing and sets the bar, not the ceiling. Its action
agreement is high because every attempt case contains ACH transfers, so the template holds all of
them; its disagreements are negative accounts that also have ACH activity, which it holds too. Its
typology accuracy is low because flow shape inside one account's window
rarely identifies AMLworld's typologies (a stack hop and a cycle hop look the same from one
account). Typology and transaction recall are where a model that reads the whole evidence should
improve.

**Not measured yet.** The single-call and multi-agent copilots on Amazon Bedrock (Nova Lite), their
cost, latency and token use, and the LLM judge. Amazon Bedrock refuses every model invocation on
this project's AWS account with "Error 002: Access to Bedrock models is not allowed for this
account": Nova Micro and Nova Lite, from the console playground and from the Converse API,
although the account lists both models as authorised and available and the Bedrock use-case form
was submitted on 2026-12-26. An AWS Support case opened on 2026-12-30 is unresolved. The harness,
the release gate (`configs/eval_thresholds.yaml`), the guardrail cost accounting and the workflow
(`.github/workflows/evals.yml`) are in place; if access is granted, `make deploy` restores the
stacks, the new guardrail ID goes into the `BEDROCK_GUARDRAIL_ID` variable, and the evaluation
runs without code changes. Judge results will only be reported next to their agreement with human labels
(`evals/judge_calibration/README.md`), which do not exist yet. No number for these is given here
because none has been measured.

## 14. Drift between the training data and the hold-out

The drift job (`muletrace monitor drift`, configuration in `configs/monitoring.yaml`) compares
each hold-out day, scored by the released model, with the last training snapshot (6 September):
population stability index (PSI) over the reference deciles and the two-sample KS statistic, on
the score and on the five most important features. Alerts fire above a PSI of
0.25 or a KS of 0.10.

| Day | Score PSI | Score KS | Largest PSI among alerting features | Account age PSI (report only) |
|---|---:|---:|---|---:|
| 7 Sep | 0.0155 | 0.0651 | ach_inflow_share (0.0025) | 6.14 |
| 8 Sep | 0.0181 | 0.0645 | sender_mean_out_degree (0.0085) | 7.91 |
| 9 Sep | 0.0196 | 0.0337 | sender_mean_out_degree (0.0388) | 7.91 |

**Reading.** The score distribution is stable across the hold-out, and so are the alerting
features. Account age is not, by construction: it is measured from the first transaction in the
data (1 September 2022), so every account ages 24 hours a day and its distribution moves
further from the reference every day. It is kept in the report and left out of alerting, and the
model card lists the underlying limitation: part of what the model learned about new accounts is
an artefact of the data window.

## 15. The deployed system

The seven stacks ran on AWS (us-east-1) on 2 and 3 December 2026 with the model trained on the
laptop and promoted through the SageMaker model registry. The numbers below come from
`scripts/benchmark_api.py`, `scripts/record_deployed_runs.py` and
`scripts/exercise_kill_switch.py`; `docs/performance.md` and `docs/cost.md` explain how each was
measured.

**Score API** (HI-Small, as-of 2022-09-09): 5 forced cold starts and
200 warm requests per memory size, through the HTTP API with IAM authorisation, Lambda
(arm64) and DynamoDB. Client times are taken on the operator's laptop, outside AWS, so
they include the network round trip to us-east-1; API Gateway latency is the server-side time.

| Memory | Warm API Gateway latency p50 / p99 (ms) | Warm billed p50 (ms) | Cold start: initialisation / billed p50 (ms) | Cold client p50 (ms) | Warm client p50 (ms) | Peak memory (MB) |
|---|---:|---:|---:|---:|---:|---:|
| 512 MB | 45.7 / 63.0 | 16 | 671 / 2,552 | 3,309 | 530 | 160 |
| 1,024 MB | 42.8 / 73.6 | 11 | 668 / 1,661 | 2,445 | 529 | 160 |
| 1,769 MB | 38.8 / 57.4 | 9 | 678 / 1,396 | 2,093 | 526 | 158 |

The scoring image is 280,254,405 bytes in Amazon ECR.

**Daily batch runs** (Step Functions: snapshot, features to DynamoDB, scores to S3), compared with
the laptop's cached snapshots and the local model:

| As-of day | Accounts | Wall time (s) | Billed: snapshot / score (ms) | Peak memory: snapshot / score (MB) | DynamoDB write units | Scores matched | Largest probability difference |
|---|---:|---:|---:|---:|---:|---:|---:|
| 6 Sep | 274,997 | 366.8 | 15,978 / 350,057 | 1,142 / 773 | 338,142 | 274,997 of 274,997 | 0.0 |
| 9 Sep | 250,313 | 347.2 | 52,069 / 283,832 | 1,272 / 667 | 313,240 | 250,313 of 250,313 | 0.0 |

**Drift job** on AWS, 2022-09-09 against 2022-09-06: score PSI
0.0196 and KS 0.0337, the same values as the laptop's report for that day (section 14).

**Kill switch**, tested on purpose on 2026-12-03T02:51:52+00:00: every function's concurrency reached zero
4.3 s after the test published a message to the kill-switch topic, and the score API answered
503 instead of 200. Restoring took 1.5 s and the API answered
200 again.

**Cost.** The cost figures are not generated files: they are read from AWS Cost Explorer or
derived by arithmetic on measured usage and published prices, with every step in
`docs/cost.md`.

| Measure | Value | Status |
|---|---:|---|
| AWS cost from 2026-11-27 to 2026-12-08, before credits | US$0.44, of which DynamoDB US$0.41 | Measured (Cost Explorer) |
| Daily batch run, 6 / 9 September | US$0.23 / US$0.21, about 94% of it DynamoDB writes | Derived from measured usage |
| 1,000 warm scores | about US$0.0014 | Derived from measured durations |
| Copilot model cost per case, upper bound | US$0.0048 | Derived from the token budget |
| Cost per copilot case | — | Not measured yet (section 13) |

## 16. Limitations of this evaluation

- Three hold-out days and ten days of data in total: nothing here describes behaviour over weeks.
- One random seed per model; the bootstrap covers sampling of accounts, not training randomness.
- Labels are perfect apart from the modelled delay; real labels are partial and biased.
- Hyper-parameters were chosen on the first fold only, which protects the hold-out but may leave
  later folds slightly under-tuned.
- The copilot evaluation covers one dataset (HI-Small) and, so far, only the template baseline.
- Account age is measured from the start of the data, not from account opening (section 14).
- The deployed system was exercised for two days on one dataset: five cold starts and 200 warm
  requests per memory size, two daily runs and one drift run. It says nothing about sustained
  load, concurrency above the reserved limits or behaviour over weeks.
