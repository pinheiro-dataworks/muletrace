import json
import re
import tarfile
from pathlib import Path

import pytest

from muletrace.models.artifact_files import ARTIFACT_FILES
from muletrace.pipelines import sagemaker_training, train_entry

SPEC = sagemaker_training.TrainingJobSpec(
    job_name="muletrace-train-1",
    image_uri="123.dkr.ecr.us-east-1.amazonaws.com/train:1",
    role_arn="arn:aws:iam::123:role/sagemaker",
    snapshots_s3_uri="s3://bucket/snapshots/HI-Small/",
    output_s3_uri="s3://bucket/models/",
    checkpoint_s3_uri="s3://bucket/checkpoints/",
    hyperparameters={"num_leaves": 31, "min_data_in_leaf": 50},
)


def test_training_job_request_uses_spot_with_a_hard_limit() -> None:
    request = sagemaker_training.training_job_request(SPEC)
    assert request["EnableManagedSpotTraining"] is True
    assert request["StoppingCondition"] == {
        "MaxRuntimeInSeconds": 1800,
        "MaxWaitTimeInSeconds": 3600,
    }
    assert request["HyperParameters"] == {"num_leaves": "31", "min_data_in_leaf": "50"}
    assert request["CheckpointConfig"]["S3Uri"] == SPEC.checkpoint_s3_uri
    assert {"Key": "Project", "Value": "muletrace"} in request["Tags"]
    with pytest.raises(ValueError, match="max_wait"):
        sagemaker_training.training_job_request(
            sagemaker_training.TrainingJobSpec(**{**SPEC.__dict__, "max_wait_seconds": 60})
        )


def test_model_package_waits_for_manual_approval() -> None:
    request = sagemaker_training.model_package_request(
        "muletrace", SPEC.image_uri, "s3://bucket/models/model.tar.gz", {"valid_ap": 0.2}, "test"
    )
    assert request["ModelApprovalStatus"] == "PendingManualApproval"
    assert request["CustomerMetadataProperties"] == {"valid_ap": "0.2"}
    # A package version inherits the group's tags; SageMaker rejects its own.
    assert "Tags" not in request

    class Client:
        def create_training_job(self, **kwargs: object) -> dict:
            return {"TrainingJobArn": f"arn:job/{kwargs['TrainingJobName']}"}

        def create_model_package(self, **kwargs: object) -> dict:
            return {"ModelPackageArn": f"arn:package/{kwargs['ModelPackageGroupName']}"}

    assert sagemaker_training.start_training(Client(), SPEC) == "arn:job/muletrace-train-1"
    assert sagemaker_training.register_model(Client(), request) == "arn:package/muletrace"


def test_hyperparameters_are_restored_to_integers() -> None:
    assert train_entry.parse_hyperparameters({"num_leaves": "31", "objective": "binary"}) == {
        "num_leaves": 31,
        "objective": "binary",
    }


def test_the_metric_definition_matches_what_the_entry_point_prints() -> None:
    request = sagemaker_training.training_job_request(SPEC)
    (definition,) = request["AlgorithmSpecification"]["MetricDefinitions"]
    line = json.dumps({"valid_average_precision": 0.1587})
    assert re.search(definition["Regex"], line).group(1) == "0.1587"


COMPLETED_JOB = {
    "TrainingJobName": "muletrace-hi-small-20261127-120000",
    "TrainingJobStatus": "Completed",
    "AlgorithmSpecification": {"TrainingImage": SPEC.image_uri},
    "ModelArtifacts": {"S3ModelArtifacts": "s3://bucket/models/job/output/model.tar.gz"},
    "FinalMetricDataList": [{"MetricName": "valid_average_precision", "Value": 0.16}],
}


def test_a_completed_job_is_registered_for_manual_approval() -> None:
    request = sagemaker_training.registration_request(COMPLETED_JOB, "muletrace-mule-risk")
    assert request["ModelPackageGroupName"] == "muletrace-mule-risk"
    assert request["ModelApprovalStatus"] == "PendingManualApproval"
    (container,) = request["InferenceSpecification"]["Containers"]
    assert container == {
        "Image": SPEC.image_uri,
        "ModelDataUrl": "s3://bucket/models/job/output/model.tar.gz",
    }
    assert request["CustomerMetadataProperties"] == {
        "training_job": "muletrace-hi-small-20261127-120000",
        "valid_average_precision": "0.16",
    }


def test_an_unfinished_job_is_not_registered() -> None:
    running = {**COMPLETED_JOB, "TrainingJobStatus": "InProgress"}
    with pytest.raises(ValueError, match="InProgress"):
        sagemaker_training.registration_request(running, "muletrace-mule-risk")


LOCAL_METADATA = {
    "dataset": "HI-Small",
    "model": "lgbm_tabular_graph",
    "trees": 430,
    "validated_on_snapshot": "2022-09-07T00:00:00",
    "feature_cache": "HI-Small-b450b0a3f4ee",
    "features": ["inflow_count_24h"],
}


def test_a_local_model_is_registered_as_local_for_manual_approval() -> None:
    request = sagemaker_training.local_registration_request(
        LOCAL_METADATA,
        "muletrace-mule-risk",
        SPEC.image_uri,
        "s3://bucket/models/local/HI-Small-1/model.tar.gz",
    )
    assert request["ModelApprovalStatus"] == "PendingManualApproval"
    assert request["InferenceSpecification"]["Containers"] == [
        {
            "Image": SPEC.image_uri,
            "ModelDataUrl": "s3://bucket/models/local/HI-Small-1/model.tar.gz",
        }
    ]
    assert request["CustomerMetadataProperties"] == {
        "source": "local train-final",
        "dataset": "HI-Small",
        "model": "lgbm_tabular_graph",
        "trees": "430",
        "validated_on_snapshot": "2022-09-07T00:00:00",
        "feature_cache": "HI-Small-b450b0a3f4ee",
    }
    assert "not a SageMaker training job" in request["ModelPackageDescription"]


def test_a_packed_artefact_holds_exactly_what_promotion_extracts(tmp_path: Path) -> None:
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    for name in ARTIFACT_FILES:
        (model_dir / name).write_text(name, "utf-8")
    archive = tmp_path / "model.tar.gz"
    sagemaker_training.pack_artifact(model_dir, archive)
    with tarfile.open(archive, "r:gz") as bundle:
        assert sorted(bundle.getnames()) == sorted(ARTIFACT_FILES)

    (model_dir / ARTIFACT_FILES[0]).unlink()
    with pytest.raises(FileNotFoundError, match=ARTIFACT_FILES[0]):
        sagemaker_training.pack_artifact(model_dir, archive)
