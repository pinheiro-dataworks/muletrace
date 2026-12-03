"""Start the Spot training job in SageMaker, or register a finished one.

Run after deployment, with an AWS profile that may use the training role. The values come from
the stack outputs: ``DataBucketName`` (MuleTrace-Storage), ``TrainingRoleArn`` and
``TrainingImageUri`` (MuleTrace-Training). The job trains the same model as
``muletrace models train-final`` and writes ``model.tar.gz`` under ``s3://<bucket>/models/``.
When it has finished, ``--register <job-name>`` adds it to the model registry as
``PendingManualApproval``; approving it there promotes it to the scorer.

``--register-local <model-dir>`` registers a model trained by ``muletrace models train-final``
instead: it packs the artefact into ``model.tar.gz``, uploads it under ``models/local/`` and
registers it the same way, with a description that says it did not come from SageMaker.

Usage:
    uv run python scripts/start_training_job.py --bucket <data-bucket> --role-arn <training-role>
        --image-uri <training-image> [--dataset HI-Small]
    uv run python scripts/start_training_job.py --register <job-name>
    uv run python scripts/start_training_job.py --register-local artifacts/models/HI-Small
        --bucket <data-bucket> --image-uri <training-image>
"""

from __future__ import annotations

import argparse
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import boto3
import yaml

from muletrace.models.artifact_files import METADATA_FILE
from muletrace.pipelines.sagemaker_training import (
    MODEL_PACKAGE_GROUP,
    TrainingJobSpec,
    local_registration_request,
    pack_artifact,
    register_model,
    registration_request,
    start_training,
)


def start(bucket: str, role_arn: str, image_uri: str, dataset: str) -> str:
    """Upload the cached snapshots and start the job; returns its ARN."""
    s3 = boto3.client("s3")
    snapshots = sorted(Path("artifacts/features").glob(f"{dataset}-*/*.parquet"))
    if not snapshots:
        raise SystemExit("No cached snapshots: run `muletrace features build` first.")
    for path in snapshots:
        s3.upload_file(str(path), bucket, f"snapshots/{dataset}/training/{path.name}")

    backtest = yaml.safe_load(Path(f"docs/generated/backtest_{dataset}.yaml").read_text("utf-8"))
    stamp = datetime.now(tz=UTC).strftime("%Y%m%d-%H%M%S")
    spec = TrainingJobSpec(
        job_name=f"muletrace-{dataset.lower()}-{stamp}",
        image_uri=image_uri,
        role_arn=role_arn,
        snapshots_s3_uri=f"s3://{bucket}/snapshots/{dataset}/training/",
        output_s3_uri=f"s3://{bucket}/models/",
        checkpoint_s3_uri=f"s3://{bucket}/checkpoints/{stamp}/",
        hyperparameters=backtest["chosen_params"]["lgbm_tabular_graph"],
    )
    return start_training(boto3.client("sagemaker"), spec)


def register(job_name: str, group_name: str) -> str:
    """Register a completed job's model; returns the model-package ARN."""
    sagemaker = boto3.client("sagemaker")
    job = sagemaker.describe_training_job(TrainingJobName=job_name)
    return register_model(sagemaker, registration_request(job, group_name))


def register_local(model_dir: Path, bucket: str, image_uri: str, group_name: str) -> str:
    """Pack, upload and register a locally trained model; returns the model-package ARN."""
    metadata = json.loads((model_dir / METADATA_FILE).read_text("utf-8"))
    stamp = datetime.now(tz=UTC).strftime("%Y%m%d-%H%M%S")
    key = f"models/local/{metadata['dataset']}-{stamp}/model.tar.gz"
    with tempfile.TemporaryDirectory() as work:
        archive = Path(work) / "model.tar.gz"
        pack_artifact(model_dir, archive)
        boto3.client("s3").upload_file(str(archive), bucket, key)
    request = local_registration_request(metadata, group_name, image_uri, f"s3://{bucket}/{key}")
    return register_model(boto3.client("sagemaker"), request)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bucket")
    parser.add_argument("--role-arn")
    parser.add_argument("--image-uri")
    parser.add_argument("--dataset", default="HI-Small")
    parser.add_argument("--register", metavar="JOB_NAME", help="register a completed job")
    parser.add_argument(
        "--register-local", metavar="MODEL_DIR", type=Path, help="register a local artefact"
    )
    parser.add_argument("--group", default=MODEL_PACKAGE_GROUP, help="model package group")
    args = parser.parse_args()

    if args.register:
        print(register(args.register, args.group))
        return
    if args.register_local:
        if not (args.bucket and args.image_uri):
            parser.error("--bucket and --image-uri are required with --register-local")
        print(register_local(args.register_local, args.bucket, args.image_uri, args.group))
        return
    if not (args.bucket and args.role_arn and args.image_uri):
        parser.error("--bucket, --role-arn and --image-uri are required to start a job")
    print(start(args.bucket, args.role_arn, args.image_uri, args.dataset))


if __name__ == "__main__":
    main()
