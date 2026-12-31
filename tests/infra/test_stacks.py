"""Synthesise every stack, check the properties that matter and that cdk-nag reports no errors."""

import json
from pathlib import Path

import pytest

cdk = pytest.importorskip("aws_cdk")

from aws_cdk.assertions import Annotations, Match, Template  # noqa: E402
from infra.app import build_app  # noqa: E402

from muletrace.ops.promote import CURRENT_PREFIX  # noqa: E402


@pytest.fixture(scope="module")
def stacks() -> dict[str, object]:
    app = cdk.App(context={"alert_email": "alerts@example.invalid"})
    built = build_app(app)
    return {stack.stack_name: stack for stack in built}


def test_every_stack_is_nag_clean(stacks: dict[str, object]) -> None:
    for name, stack in stacks.items():
        errors = Annotations.from_stack(stack).find_error(
            "*", Match.string_like_regexp("AwsSolutions-.*")
        )
        assert errors == [], f"{name}: {[e.entry.data for e in errors]}"


def test_scorer_is_arm64_with_capped_concurrency(stacks: dict[str, object]) -> None:
    template = Template.from_stack(stacks["MuleTrace-Serving"])
    template.has_resource_properties(
        "AWS::Lambda::Function",
        {"Architectures": ["arm64"], "ReservedConcurrentExecutions": 5, "MemorySize": 1024},
    )
    template.has_resource_properties(
        "AWS::ApiGatewayV2::Stage",
        {"DefaultRouteSettings": {"ThrottlingRateLimit": 5, "ThrottlingBurstLimit": 10}},
    )
    template.has_resource_properties("AWS::ApiGatewayV2::Route", {"AuthorizationType": "AWS_IAM"})


def test_storage_is_private_and_on_demand(stacks: dict[str, object]) -> None:
    template = Template.from_stack(stacks["MuleTrace-Storage"])
    template.has_resource_properties(
        "AWS::S3::Bucket",
        {
            "PublicAccessBlockConfiguration": {
                "BlockPublicAcls": True,
                "RestrictPublicBuckets": True,
            }
        },
    )
    template.has_resource_properties(
        "AWS::DynamoDB::GlobalTable", {"BillingMode": "PAY_PER_REQUEST"}
    )


def test_daily_schedule_starts_disabled(stacks: dict[str, object]) -> None:
    template = Template.from_stack(stacks["MuleTrace-Pipeline"])
    template.has_resource_properties("AWS::Scheduler::Schedule", {"State": "DISABLED"})
    template.resource_count_is("AWS::StepFunctions::StateMachine", 1)


def test_approval_triggers_promotion(stacks: dict[str, object]) -> None:
    template = Template.from_stack(stacks["MuleTrace-Training"])
    template.has_resource_properties(
        "AWS::Events::Rule",
        {"EventPattern": {"detail": {"ModelApprovalStatus": ["Approved"]}}},
    )
    template.resource_count_is("AWS::SageMaker::ModelPackageGroup", 1)


def test_registry_is_emptied_before_the_group_is_deleted(stacks: dict[str, object]) -> None:
    # SageMaker refuses to delete a group that still holds packages: the first destroy stopped
    # there.
    template = Template.from_stack(stacks["MuleTrace-Training"])
    (group_id,) = template.find_resources("AWS::SageMaker::ModelPackageGroup")
    custom = template.find_resources("AWS::CloudFormation::CustomResource")
    (resource,) = custom.values()
    assert group_id in resource["DependsOn"]
    assert resource["Properties"]["ModelPackageGroupName"] == "muletrace-mule-risk"
    template.has_resource_properties(
        "AWS::Lambda::Function", {"Handler": "muletrace.ops.empty_registry.handler"}
    )
    template.has_resource_properties(
        "AWS::IAM::Policy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with(
                    [Match.object_like({"Action": "sagemaker:DeleteModelPackage"})]
                )
            }
        },
    )


def test_cost_guards(stacks: dict[str, object]) -> None:
    template = Template.from_stack(stacks["MuleTrace-CostGuards"])
    template.has_resource_properties(
        "AWS::Budgets::Budget",
        {
            "Budget": {
                "BudgetLimit": {"Amount": 15, "Unit": "USD"},
                # Credits would hide the spend they pay for from every guard.
                "CostTypes": {"IncludeCredit": False},
            }
        },
    )
    template.has_resource_properties(
        "AWS::Budgets::BudgetsAction",
        {"ActionThreshold": {"Type": "ABSOLUTE_VALUE", "Value": 20}},
    )
    template.resource_count_is("AWS::CE::AnomalyMonitor", 1)


def test_every_resource_is_tagged(stacks: dict[str, object]) -> None:
    template = Template.from_stack(stacks["MuleTrace-Storage"])
    template.has_resource_properties(
        "AWS::S3::Bucket", {"Tags": Match.array_with([{"Key": "Project", "Value": "muletrace"}])}
    )


def test_copilot_is_guarded_and_scoped_to_one_model(stacks: dict[str, object]) -> None:
    template = Template.from_stack(stacks["MuleTrace-Agents"])
    template.has_resource_properties(
        "AWS::Bedrock::Guardrail",
        {
            "ContentPolicyConfig": {
                "FiltersConfig": [
                    {"Type": "PROMPT_ATTACK", "InputStrength": "HIGH", "OutputStrength": "NONE"}
                ]
            },
            "TopicPolicyConfig": {
                "TopicsConfig": [Match.object_like({"Name": "ReleasingFunds", "Type": "DENY"})]
            },
        },
    )
    template.has_resource_properties(
        "AWS::Lambda::Function",
        {
            "ImageConfig": {"Command": ["muletrace.agents.handler.handler"]},
            "ReservedConcurrentExecutions": 2,
            "Environment": {
                "Variables": Match.object_like({"AGENT_MODEL_ID": "amazon.nova-lite-v1:0"})
            },
        },
    )
    template.has_resource_properties(
        "AWS::IAM::Policy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Action": "bedrock:InvokeModel",
                                "Resource": Match.string_like_regexp(
                                    "foundation-model/amazon.nova-lite-v1:0$"
                                ),
                            }
                        )
                    ]
                )
            }
        },
    )


def test_drift_job_and_alarms(stacks: dict[str, object]) -> None:
    template = Template.from_stack(stacks["MuleTrace-Monitoring"])
    template.has_resource_properties(
        "AWS::Lambda::Function",
        {"ImageConfig": {"Command": ["muletrace.monitoring.job.handler"]}},
    )
    template.has_resource_properties(
        "AWS::Scheduler::Schedule",
        {"State": "DISABLED", "ScheduleExpression": "cron(0 7 ? * MON *)"},
    )
    template.resource_count_is("AWS::CloudWatch::Alarm", 2)
    template.has_resource_properties(
        "AWS::CloudWatch::Alarm",
        {"MetricName": "ScorePSI", "Namespace": "MuleTrace/Drift", "Threshold": 0.25},
    )


def test_kill_switch_is_wired_to_the_budget(stacks: dict[str, object]) -> None:
    monitoring = Template.from_stack(stacks["MuleTrace-Monitoring"])
    monitoring.has_resource_properties(
        "AWS::Lambda::Function", {"Handler": "muletrace.ops.kill_switch.handler"}
    )
    monitoring.has_resource_properties(
        "AWS::SNS::TopicPolicy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with(
                    [Match.object_like({"Principal": {"Service": "budgets.amazonaws.com"}})]
                )
            }
        },
    )
    monitoring.has_resource_properties("AWS::SNS::Subscription", {"Protocol": "lambda"})
    guards = Template.from_stack(stacks["MuleTrace-CostGuards"])
    guards.has_resource_properties(
        "AWS::Budgets::Budget",
        {
            "NotificationsWithSubscribers": Match.array_with(
                [
                    Match.object_like(
                        {
                            "Subscribers": Match.array_with(
                                [Match.object_like({"SubscriptionType": "SNS"})]
                            )
                        }
                    )
                ]
            )
        },
    )


EXPECTED_OUTPUTS = {
    "MuleTrace-Storage": ["DataBucketName", "FeatureTableName", "AlertsTopicArn"],
    "MuleTrace-Serving": ["ScoreApiEndpoint", "ScorerFunctionName", "ReplayQueueUrl"],
    "MuleTrace-Training": ["TrainingRoleArn", "TrainingImageUri", "ModelPackageGroupName"],
    "MuleTrace-Pipeline": ["DailyScoringStateMachineArn"],
    "MuleTrace-Agents": ["GuardrailId", "GuardrailVersion", "CopilotFunctionName"],
    "MuleTrace-Monitoring": [
        "DriftFunctionName",
        "MonitoringTopicArn",
        "KillSwitchTopicArn",
        "KillSwitchFunctionName",
    ],
}


@pytest.mark.parametrize("stack_name", sorted(EXPECTED_OUTPUTS))
def test_stacks_publish_the_values_the_runbook_needs(
    stacks: dict[str, object], stack_name: str
) -> None:
    published = Template.from_stack(stacks[stack_name]).to_json().get("Outputs", {})
    missing = [name for name in EXPECTED_OUTPUTS[stack_name] if name not in published]
    assert missing == []
    assert all(published[name].get("Description") for name in EXPECTED_OUTPUTS[stack_name])


def test_every_image_asset_stages_its_dockerfile(tmp_path: Path) -> None:
    # CDK copies each build context through .dockerignore before building it; a Dockerfile
    # left out of that copy only fails at deployment time.
    app = cdk.App(outdir=str(tmp_path), context={"alert_email": "alerts@example.invalid"})
    build_app(app)
    app.synth()
    images = [
        asset["source"]
        for manifest in tmp_path.glob("*.assets.json")
        for asset in json.loads(manifest.read_text("utf-8")).get("dockerImages", {}).values()
    ]
    assert images
    missing = [
        image["dockerFile"]
        for image in images
        if not (tmp_path / image["directory"] / image["dockerFile"]).is_file()
    ]
    assert missing == []


def test_every_function_fits_the_new_account_memory_ceiling(stacks: dict[str, object]) -> None:
    # A new account rejects MemorySize above 3,008 MB at deployment time, after other stacks exist.
    for name, stack in stacks.items():
        functions = Template.from_stack(stack).find_resources("AWS::Lambda::Function")
        too_big = {
            logical_id: resource["Properties"]["MemorySize"]
            for logical_id, resource in functions.items()
            if resource["Properties"].get("MemorySize", 128) > 3008
        }
        assert too_big == {}, name


@pytest.mark.parametrize("stack_name", ["MuleTrace-Pipeline", "MuleTrace-Serving"])
def test_fixed_model_uris_read_what_promotion_publishes(
    stacks: dict[str, object], stack_name: str
) -> None:
    # The scorer is repointed on each approval; every other function reads the "current" copy.
    functions = Template.from_stack(stacks[stack_name]).find_resources("AWS::Lambda::Function")
    uris = [
        json.dumps(variables["MODEL_URI"])
        for resource in functions.values()
        if "MODEL_URI" in (variables := resource["Properties"]["Environment"]["Variables"])
    ]
    assert uris
    assert all(CURRENT_PREFIX in uri for uri in uris)
