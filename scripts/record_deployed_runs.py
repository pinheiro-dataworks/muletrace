"""Record what the deployed batch path did: daily runs, drift, and parity with the laptop.

For each requested day the script reads the latest successful execution of the daily scoring
state machine, the ``REPORT`` lines its two Lambda functions wrote during it (duration, peak
memory, initialisation), any initialisation that timed out, and the write capacity the feature
table consumed meanwhile (CloudWatch ``ConsumedWriteCapacityUnits``). It then downloads the snapshot
and the scores that execution wrote and compares them with the cached local snapshot and with
the local model scoring that snapshot. For the drift day it compares the report the drift Lambda
stored with the locally generated drift report, and records the size of the scoring image in
ECR. Results go to
``docs/generated/deployed_runs.yaml``.

Run after ``aws login`` to the deployed account (boto3 reads the session through
``botocore[crt]``, in the ``dev`` group).

Usage:
    uv run python scripts/record_deployed_runs.py --bucket <DataBucketName>
        --state-machine-arn <DailyScoringStateMachineArn> --drift-function <DriftFunctionName>
        --feature-table <FeatureTableName> --scorer-function <ScorerFunctionName>
        [--days 2022-09-06 2022-09-09] [--drift-day 2022-09-09]
"""

from __future__ import annotations

import argparse
import json
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
import polars as pl
import yaml
from polars.testing import assert_frame_equal

from muletrace.models.artifact import load_artifact
from muletrace.serialization import to_builtin
from muletrace.serving.batch import score_snapshot
from muletrace.serving.benchmark import minute_window, parse_report

OUTPUT = Path("docs/generated/deployed_runs.yaml")
DATASET = "HI-Small"
FEATURE_CACHE = Path("artifacts/features/HI-Small-b450b0a3f4ee")
MODEL_DIR = Path("artifacts/models/HI-Small")
LOCAL_DRIFT = Path("docs/generated/drift_HI-Small.yaml")
REGION = "us-east-1"


def log_lines(logs: Any, group: str, start: datetime, end: datetime) -> list[str]:  # noqa: ANN401
    """Messages written to ``group`` between ``start`` and ``end``."""
    pages = logs.get_paginator("filter_log_events").paginate(
        logGroupName=group,
        startTime=int(start.timestamp() * 1000),
        endTime=int(end.timestamp() * 1000),
    )
    return [event["message"] for page in pages for event in page["events"]]


def function_figures(lines: list[str]) -> dict[str, Any]:
    """The function's ``REPORT`` figures and how many initialisations timed out."""
    reports = [report for report in map(parse_report, lines) if report is not None]
    timeouts = sum(1 for line in lines if line.startswith("INIT_REPORT") and "timeout" in line)
    return {"reports": reports, "init_timeouts": timeouts}


def consumed_writes(cloudwatch: Any, table: str, start: datetime, stop: datetime) -> float:  # noqa: ANN401
    """Write capacity units ``table`` consumed in the whole minutes covering start..stop."""
    first, last, period = minute_window(start.timestamp(), stop.timestamp())
    points = cloudwatch.get_metric_statistics(
        Namespace="AWS/DynamoDB",
        MetricName="ConsumedWriteCapacityUnits",
        Dimensions=[{"Name": "TableName", "Value": table}],
        StartTime=datetime.fromtimestamp(first, tz=UTC),
        EndTime=datetime.fromtimestamp(last, tz=UTC),
        Period=period,
        Statistics=["Sum"],
    )["Datapoints"]
    return float(sum(point["Sum"] for point in points))


def latest_execution(sfn: Any, arn: str, day: str) -> dict[str, Any]:  # noqa: ANN401
    """The most recent successful execution whose input is ``day``."""
    pages = sfn.get_paginator("list_executions").paginate(
        stateMachineArn=arn, statusFilter="SUCCEEDED"
    )
    for summary in (item for page in pages for item in page["executions"]):
        execution = sfn.describe_execution(executionArn=summary["executionArn"])
        if json.loads(execution["input"]).get("as_of") == day:
            return dict(execution)
    raise SystemExit(f"No successful execution for {day}")


def pipeline_groups(lambda_client: Any) -> dict[str, str]:  # noqa: ANN401
    """Log group of each pipeline step, keyed by step name."""
    groups = {}
    pages = lambda_client.get_paginator("list_functions").paginate()
    for function in (item for page in pages for item in page["Functions"]):
        for step in ("BuildSnapshot", "ScoreAndPublish"):
            if function["FunctionName"].startswith(f"MuleTrace-Pipeline-{step}"):
                groups[step] = function["LoggingConfig"]["LogGroup"]
    return groups


def parity(s3: Any, bucket: str, day: str, work: Path) -> dict[str, Any]:  # noqa: ANN401
    """Compare the cloud snapshot and scores with the laptop's."""
    paths = {}
    for kind in ("snapshots", "scores"):
        paths[kind] = work / f"{kind}-{day}.parquet"
        s3.download_file(bucket, f"{kind}/{DATASET}/{day}.parquet", str(paths[kind]))
    cloud = pl.read_parquet(paths["snapshots"])
    local = pl.read_parquet(FEATURE_CACHE / f"{day.replace('-', '')}T0000.parquet")
    columns = sorted(cloud.columns)
    try:
        assert_frame_equal(
            cloud.sort("account_id").select(columns),
            local.sort("account_id").select(columns),
            check_dtypes=False,
        )
        snapshot_equal = True
    except AssertionError:
        snapshot_equal = False
    scores = pl.read_parquet(paths["scores"]).join(
        score_snapshot(cloud, load_artifact(MODEL_DIR)), on="account_id", suffix="_local"
    )
    return {
        "accounts": cloud.height,
        "columns": len(columns),
        "snapshot_equals_local_cache": snapshot_equal,
        "scored_accounts_matched": scores.height,
        "max_abs_raw_score_diff": _max_abs_diff(scores, "raw_score"),
        "max_abs_probability_diff": _max_abs_diff(scores, "probability"),
    }


def _max_abs_diff(joined: pl.DataFrame, column: str) -> float:
    """Largest absolute difference between the cloud and local values of ``column``."""
    return float(joined.select((pl.col(column) - pl.col(f"{column}_local")).abs().max()).item())


def daily_run(
    args: argparse.Namespace, day: str, clients: dict[str, Any], work: Path
) -> dict[str, Any]:
    """Execution, per-step Lambda figures and parity for one day."""
    execution = latest_execution(clients["sfn"], args.state_machine_arn, day)
    start, stop = execution["startDate"], execution["stopDate"]
    steps = {
        step: function_figures(
            log_lines(clients["logs"], group, start, stop + timedelta(minutes=1))
        )
        for step, group in pipeline_groups(clients["lambda"]).items()
    }
    return {
        "as_of": day,
        "execution": execution["name"],
        "started": start.isoformat(timespec="seconds"),
        "wall_s": round((stop - start).total_seconds(), 1),
        "output": json.loads(execution["output"])["last_step"]["result"],
        "steps": steps,
        "feature_table_write_units": consumed_writes(
            clients["cloudwatch"], args.feature_table, start, stop
        ),
        "parity": parity(clients["s3"], args.bucket, day, work),
    }


def drift_run(args: argparse.Namespace, clients: dict[str, Any]) -> dict[str, Any]:
    """The stored drift report, its Lambda figures and its match with the local report."""
    key = f"monitoring/drift/{DATASET}/{args.drift_day}.json"
    stored = clients["s3"].get_object(Bucket=args.bucket, Key=key)
    report = json.loads(stored["Body"].read())
    written: datetime = stored["LastModified"]
    group = clients["lambda"].get_function_configuration(FunctionName=args.drift_function)[
        "LoggingConfig"
    ]["LogGroup"]
    lines = log_lines(
        clients["logs"], group, written - timedelta(minutes=15), written + timedelta(minutes=1)
    )
    local = yaml.safe_load(LOCAL_DRIFT.read_text("utf-8"))["days"][args.drift_day]
    cloud = {name: report[name] for name in ("score", "features", "max_feature_psi", "alerts")}
    return {
        "current_day": args.drift_day,
        "reference_day": report["reference_day"],
        "report_key": key,
        "score": report["score"],
        "alerts": report["alerts"],
        "equals_local_report": cloud == local,
        "lambda": function_figures(lines),
    }


def scorer_image(lambda_client: Any, ecr: Any, function_name: str) -> dict[str, Any]:  # noqa: ANN401
    """The scoring function's image and its size as stored in ECR."""
    uri = lambda_client.get_function(FunctionName=function_name)["Code"]["ImageUri"]
    repository, tag = uri.split("/", 1)[1].rsplit(":", 1)
    detail = ecr.describe_images(repositoryName=repository, imageIds=[{"imageTag": tag}])[
        "imageDetails"
    ][0]
    return {"image_tag": tag, "ecr_size_bytes": detail["imageSizeInBytes"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--state-machine-arn", required=True)
    parser.add_argument("--drift-function", required=True)
    parser.add_argument("--feature-table", required=True)
    parser.add_argument("--scorer-function", required=True)
    parser.add_argument("--days", nargs="+", default=["2022-09-06", "2022-09-09"])
    parser.add_argument("--drift-day", default="2022-09-09")
    args = parser.parse_args()

    clients = {
        name: boto3.client(name, REGION)
        for name in ("stepfunctions", "logs", "lambda", "s3", "cloudwatch", "ecr")
    }
    clients["sfn"] = clients.pop("stepfunctions")
    with tempfile.TemporaryDirectory() as work:
        runs = [daily_run(args, day, clients, Path(work)) for day in args.days]
    result = {
        "scope": "deployed batch path on AWS (us-east-1), compared with the laptop's cached "
        "snapshots, local model and local drift report",
        "dataset": DATASET,
        "daily_runs": runs,
        "drift": drift_run(args, clients),
        "scorer_image": scorer_image(clients["lambda"], clients["ecr"], args.scorer_function),
    }
    header = "# Generated by `scripts/record_deployed_runs.py`. Do not edit by hand.\n"
    text = yaml.safe_dump(to_builtin(result), sort_keys=False)
    OUTPUT.write_text(header + text, encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()
