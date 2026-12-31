import pytest

from muletrace.ops.empty_registry import on_event, package_arns

GROUP = "muletrace-mule-risk"


class FakeSageMaker:
    """Two pages of model packages; records deletions."""

    def __init__(self) -> None:
        self.pages = {
            None: {
                "ModelPackageSummaryList": [{"ModelPackageArn": f"{GROUP}/1"}],
                "NextToken": "page-2",
            },
            "page-2": {"ModelPackageSummaryList": [{"ModelPackageArn": f"{GROUP}/2"}]},
        }
        self.deleted: list[str] = []

    def list_model_packages(self, ModelPackageGroupName: str, NextToken: str | None = None) -> dict:  # noqa: N803
        assert ModelPackageGroupName == GROUP
        return self.pages[NextToken]

    def delete_model_package(self, ModelPackageName: str) -> None:  # noqa: N803
        self.deleted.append(ModelPackageName)


def test_package_arns_follows_pagination() -> None:
    assert package_arns(FakeSageMaker(), GROUP) == [f"{GROUP}/1", f"{GROUP}/2"]


def test_delete_removes_every_package() -> None:
    client = FakeSageMaker()
    result = on_event({"RequestType": "Delete"}, sagemaker=client, group=GROUP)
    assert client.deleted == [f"{GROUP}/1", f"{GROUP}/2"]
    assert result == {"PhysicalResourceId": f"empty-registry-{GROUP}"}


@pytest.mark.parametrize("request_type", ["Create", "Update"])
def test_create_and_update_change_nothing(request_type: str) -> None:
    client = FakeSageMaker()
    result = on_event({"RequestType": request_type}, sagemaker=client, group=GROUP)
    assert client.deleted == []
    assert result["PhysicalResourceId"] == f"empty-registry-{GROUP}"


def test_empty_group_needs_no_deletion() -> None:
    client = FakeSageMaker()
    client.pages = {None: {"ModelPackageSummaryList": []}}
    on_event({"RequestType": "Delete"}, sagemaker=client, group=GROUP)
    assert client.deleted == []
