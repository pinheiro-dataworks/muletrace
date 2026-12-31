"""Empty the model registry when the training stack is deleted.

SageMaker refuses to delete a model package group that still contains model packages, so
``cdk destroy`` stopped at the training stack once a model had been registered. This custom
resource sits next to the group and is deleted before it: on ``Delete`` it deletes every package
version in the group. ``Create`` and ``Update`` change nothing. The model artefacts themselves
live in the data bucket and in the GitHub release; the registry only points at them. Clients are
injectable so the logic is tested locally.
"""

from __future__ import annotations

import os
from typing import Any


def package_arns(sagemaker: Any, group: str) -> list[str]:  # noqa: ANN401 - boto3 client
    """Every model package ARN in ``group``, following pagination."""
    arns: list[str] = []
    request: dict[str, Any] = {"ModelPackageGroupName": group}
    while True:
        page = sagemaker.list_model_packages(**request)
        arns += [summary["ModelPackageArn"] for summary in page.get("ModelPackageSummaryList", [])]
        token = page.get("NextToken")
        if not token:
            return arns
        request["NextToken"] = token


def on_event(event: dict[str, Any], *, sagemaker: Any, group: str) -> dict[str, Any]:  # noqa: ANN401
    """Handle a CloudFormation custom resource event from the CDK provider framework."""
    if event["RequestType"] == "Delete":
        for arn in package_arns(sagemaker, group):
            sagemaker.delete_model_package(ModelPackageName=arn)
    return {"PhysicalResourceId": f"empty-registry-{group}"}


def handler(event: dict[str, Any], _context: object = None) -> dict[str, Any]:  # pragma: no cover
    """Lambda entry point for the custom resource provider."""
    import boto3  # noqa: PLC0415

    return on_event(
        event, sagemaker=boto3.client("sagemaker"), group=os.environ["MODEL_PACKAGE_GROUP"]
    )
