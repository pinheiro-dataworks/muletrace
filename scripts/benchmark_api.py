"""Measure the deployed score API: cold starts, warm latency and billed duration per memory size.

For each memory size the script reconfigures the scoring Lambda, forces fresh execution
environments by changing a ``BENCHMARK_RUN`` environment variable, sends one signed request per
forced cold start and then a run of warm requests, paced under the API's 5 requests-per-second
throttle. Client latency is measured here, from the laptop, so it includes the network and a new
TLS connection per request; billed duration, initialisation and peak memory come from Lambda's
``REPORT`` lines; server-side latency comes from API Gateway's ``Latency`` and
``IntegrationLatency`` metrics over the warm requests, which run in whole minutes of their own.
The function's original memory size and environment are restored at the end, even after an
error.

Run after ``aws login`` to the deployed account (boto3 reads the session through
``botocore[crt]``, in the ``dev`` group).

Usage:
    uv run python scripts/benchmark_api.py --endpoint <ScoreApiEndpoint>
        --function-name <ScorerFunctionName> [--memory 512 1024 1769] [--cold-starts 5]
        [--requests 200]
"""

from __future__ import annotations

import argparse
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3
import numpy as np
import polars as pl
import yaml
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

from muletrace.serialization import to_builtin
from muletrace.serving.benchmark import minute_window, parse_report, summarise

OUTPUT = Path("docs/generated/api_benchmark.yaml")
SNAPSHOT = Path("artifacts/features/HI-Small-b450b0a3f4ee/20220909T0000.parquet")
AS_OF = "2022-09-09"
REGION = "us-east-1"
MIN_INTERVAL_S = 0.25  # the HTTP API stage throttles at 5 requests per second
LOG_DELAY_S = 15  # REPORT lines reach CloudWatch Logs a few seconds after the invocation
METRIC_DELAY_S = 180  # API Gateway metrics reach CloudWatch within a few minutes


class SignedClient:
    """Sends SigV4-signed GET requests to the score route and times them."""

    def __init__(self, endpoint: str) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.signer = SigV4Auth(boto3.Session().get_credentials(), "execute-api", REGION)
        self.last_sent = 0.0

    def score(self, account_id: int) -> tuple[int, float]:
        """Status code and client latency in milliseconds of one request."""
        wait = MIN_INTERVAL_S - (time.perf_counter() - self.last_sent)
        if wait > 0:
            time.sleep(wait)
        url = f"{self.endpoint}/score/{account_id}?as_of={AS_OF}"
        signed = AWSRequest(method="GET", url=url)
        self.signer.add_auth(signed)
        # The endpoint is the deployed https API from the stack outputs.
        request = urllib.request.Request(url, headers=dict(signed.headers))  # noqa: S310
        self.last_sent = started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310  # nosec B310
                response.read()
                status = int(response.status)
        except urllib.error.HTTPError as error:
            status = error.code
        return status, (time.perf_counter() - started) * 1000


def reconfigure(client: Any, name: str, memory: int, variables: dict[str, str]) -> None:  # noqa: ANN401
    """Apply memory and environment, then wait until the update is live."""
    client.update_function_configuration(
        FunctionName=name, MemorySize=memory, Environment={"Variables": variables}
    )
    client.get_waiter("function_updated_v2").wait(FunctionName=name)


def reports_since(logs: Any, group: str, start_ms: int) -> list[dict[str, float]]:  # noqa: ANN401
    """Parsed ``REPORT`` lines written to ``group`` since ``start_ms``."""
    paginator = logs.get_paginator("filter_log_events")
    pages = paginator.paginate(logGroupName=group, startTime=start_ms, filterPattern="REPORT")
    parsed = (parse_report(event["message"]) for page in pages for event in page["events"])
    return [report for report in parsed if report is not None]


def wait_for_next_minute() -> None:
    """Sleep past the next minute boundary, so the next phase has its own metric periods."""
    time.sleep(60 - time.time() % 60 + 1)


def api_latency(cloudwatch: Any, api_id: str, window: tuple[float, float]) -> dict[str, Any]:  # noqa: ANN401
    """API Gateway's p50/p95/p99 ``Latency`` and ``IntegrationLatency`` over ``window``."""
    start, end, period = minute_window(*window)
    figures: dict[str, Any] = {}
    for metric in ("Latency", "IntegrationLatency"):
        points = cloudwatch.get_metric_statistics(
            Namespace="AWS/ApiGateway",
            MetricName=metric,
            Dimensions=[{"Name": "ApiId", "Value": api_id}],
            StartTime=datetime.fromtimestamp(start, tz=UTC),
            EndTime=datetime.fromtimestamp(end, tz=UTC),
            Period=period,
            ExtendedStatistics=["p50", "p95", "p99"],
        )["Datapoints"]
        stats = points[0]["ExtendedStatistics"] if points else {}
        figures[metric] = {name: round(float(value), 1) for name, value in stats.items()}
    return figures


def measure(
    args: argparse.Namespace,
    memory: int,
    accounts: list[int],
    original: dict[str, str],
    clients: tuple[Any, Any, SignedClient],
) -> dict[str, Any]:
    """Cold and warm figures for one memory size, and the warm requests' time window."""
    lambda_client, logs, api = clients
    start_ms = int(time.time() * 1000)
    cold_ms, statuses = [], []
    for run in range(args.cold_starts):
        reconfigure(
            lambda_client,
            args.function_name,
            memory,
            {**original, "BENCHMARK_RUN": f"{memory}-{run}"},
        )
        status, latency = api.score(accounts[run])
        cold_ms.append(latency)
        statuses.append(status)
    wait_for_next_minute()
    warm_ms, warm_start = [], time.time()
    for account in accounts[args.cold_starts : args.cold_starts + args.requests]:
        status, latency = api.score(account)
        warm_ms.append(latency)
        statuses.append(status)
    warm_end = time.time()
    time.sleep(LOG_DELAY_S)
    wait_for_next_minute()
    group = lambda_client.get_function_configuration(FunctionName=args.function_name)[
        "LoggingConfig"
    ]["LogGroup"]
    reports = [r for r in reports_since(logs, group, start_ms) if r.get("memory_mb") == memory]
    cold = [r for r in reports if "init_ms" in r]
    warm = [r for r in reports if "init_ms" not in r]
    return {
        "memory_mb": memory,
        "status_codes": {str(code): statuses.count(code) for code in sorted(set(statuses))},
        "cold_client_ms": summarise(cold_ms),
        "cold_init_ms": summarise([r["init_ms"] for r in cold]),
        "cold_billed_ms": summarise([r["billed_ms"] for r in cold]),
        "warm_client_ms": summarise(warm_ms),
        "warm_billed_ms": summarise([r["billed_ms"] for r in warm]),
        "max_memory_used_mb": max((r["max_memory_mb"] for r in reports), default=None),
        "warm_window": [warm_start, warm_end],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--function-name", required=True)
    parser.add_argument("--memory", type=int, nargs="+", default=[512, 1024, 1769])
    parser.add_argument("--cold-starts", type=int, default=5)
    parser.add_argument("--requests", type=int, default=200)
    args = parser.parse_args()

    ids = pl.read_parquet(SNAPSHOT, columns=["account_id"])["account_id"].to_list()
    rng = np.random.default_rng(0)
    accounts = [int(ids[i]) for i in rng.choice(len(ids), size=args.cold_starts + args.requests)]

    lambda_client, logs = boto3.client("lambda", REGION), boto3.client("logs", REGION)
    current = lambda_client.get_function_configuration(FunctionName=args.function_name)
    original = dict(current.get("Environment", {}).get("Variables", {}))
    clients = (lambda_client, logs, SignedClient(args.endpoint))
    try:
        runs = [measure(args, memory, accounts, original, clients) for memory in args.memory]
    finally:
        reconfigure(lambda_client, args.function_name, current["MemorySize"], original)

    time.sleep(METRIC_DELAY_S)
    cloudwatch, api_id = (
        boto3.client("cloudwatch", REGION),
        args.endpoint.split("//")[1].split(".")[0],
    )
    for run in runs:
        run["warm_api_gateway_ms"] = api_latency(cloudwatch, api_id, tuple(run.pop("warm_window")))

    result = {
        "scope": "deployed: client latency from the operator's laptop, outside AWS, through the "
        "HTTP API, IAM authorisation, Lambda (arm64) and DynamoDB",
        "measured_at": datetime.now(tz=UTC).isoformat(timespec="seconds"),
        "dataset": "HI-Small",
        "as_of": AS_OF,
        "model_uri": original.get("MODEL_URI"),
        "cold_starts_per_size": args.cold_starts,
        "warm_requests_per_size": args.requests,
        "runs": runs,
    }
    header = "# Generated by `scripts/benchmark_api.py`. Do not edit by hand.\n"
    text = yaml.safe_dump(to_builtin(result), sort_keys=False)
    OUTPUT.write_text(header + text, encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()
