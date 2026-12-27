import copy
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from doaia import Run, RunResult, RunWithResult, Workflow, WorkflowList
from doaia.models import RunCreateRequest, RunList, WorkflowCreateRequest, WorkflowUpdateRequest

from .spec import SPEC, example

# Every example in the contract, and the model that has to accept it. If someone adds an example
# to openapi.yaml, this table must grow too, so nothing in the contract goes untested.
RESPONSE_MODELS: dict[str, type[BaseModel]] = {
    "WorkflowListExample": WorkflowList,
    "WorkflowExample": Workflow,
    "RunQueuedExample": Run,
    "RunSyncSucceededExample": RunWithResult,
    "RunFailedExample": Run,
    "RunRetryExample": Run,
    "RunCancelRequestedExample": Run,
    "RunResultExample": RunResult,
    "RunListExample": RunList,
}
REQUEST_MODELS: dict[str, type[BaseModel]] = {"WorkflowCreateExample": WorkflowCreateRequest}


def test_every_example_in_the_contract_is_covered() -> None:
    assert set(RESPONSE_MODELS) | set(REQUEST_MODELS) == set(SPEC["components"]["examples"])


@pytest.mark.parametrize("name", sorted(RESPONSE_MODELS))
def test_response_models_accept_the_contract_examples(name: str) -> None:
    model = RESPONSE_MODELS[name].model_validate(example(name))
    assert model.model_extra == {}


@pytest.mark.parametrize("name", sorted(REQUEST_MODELS))
def test_request_models_round_trip_the_contract_examples(name: str) -> None:
    sample = example(name)
    model = REQUEST_MODELS[name].model_validate(sample)
    assert model.to_json() == sample  # type: ignore[attr-defined]


def test_timestamps_become_datetimes_and_ids_stay_text() -> None:
    run = Run.model_validate(example("RunQueuedExample"))
    assert run.created_at.year == 2026 and run.created_at.tzinfo is not None
    assert run.id == "run_01JXYZ123" and run.started_at is None and not run.is_finished


def test_a_failed_run_carries_its_failure() -> None:
    run = Run.model_validate(example("RunFailedExample"))
    assert run.is_finished and run.failure is not None
    assert run.failure.code == "STEP_FAILED" and run.failure.step_id == "generate_welcome"


def test_a_sync_result_is_a_run_with_a_result() -> None:
    run = RunWithResult.model_validate(example("RunSyncSucceededExample"))
    assert isinstance(run, Run) and run.result == {
        "welcome_message": "Welcome aboard, Alex! We are glad to have you with us."
    }


def test_steps_are_parsed_by_their_type() -> None:
    workflow = Workflow.model_validate(example("WorkflowExample"))
    first, second = workflow.steps
    assert type(first).__name__ == "AiGenerateStep" and type(second).__name__ == "DataTransformStep"
    assert workflow.outputs["welcome_message"].ref == "steps.tidy_welcome.output.value"


# ---- responses are checked, but unknown fields are kept


def test_unknown_response_fields_are_kept() -> None:
    sample = copy.deepcopy(example("RunQueuedExample"))
    sample["priority"] = "high"
    run = Run.model_validate(sample)
    assert run.model_extra == {"priority": "high"}


def test_a_missing_required_field_is_an_error() -> None:
    sample = copy.deepcopy(example("RunQueuedExample"))
    del sample["workflow_version"]
    with pytest.raises(ValidationError, match="workflow_version"):
        Run.model_validate(sample)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("attempt", "1"),
        ("status", "sleeping"),
        ("created_at", "yesterday"),
        ("workflow_version", 1.5),
    ],
)
def test_wrong_values_in_a_response_are_errors(field: str, value: Any) -> None:
    sample = copy.deepcopy(example("RunQueuedExample"))
    sample[field] = value
    with pytest.raises(ValidationError, match=field):
        Run.model_validate(sample)


def test_response_models_cannot_be_changed() -> None:
    run = Run.model_validate(example("RunQueuedExample"))
    with pytest.raises(ValidationError):
        run.status = "succeeded"  # type: ignore[misc]


# ---- requests are checked before anything is sent


def onboarding() -> dict[str, Any]:
    return copy.deepcopy(example("WorkflowCreateExample"))  # type: ignore[no-any-return]


def test_a_request_with_an_unknown_field_is_refused() -> None:
    body = onboarding()
    body["colour"] = "blue"
    with pytest.raises(ValidationError, match="colour"):
        WorkflowCreateRequest.model_validate(body)


def test_steps_with_an_unknown_type_or_field_are_refused() -> None:
    body = onboarding()
    body["steps"][0]["type"] = "http.request"
    with pytest.raises(ValidationError):
        WorkflowCreateRequest.model_validate(body)
    body = onboarding()
    body["steps"][0]["speed"] = "fast"
    with pytest.raises(ValidationError, match="speed"):
        WorkflowCreateRequest.model_validate(body)


def test_step_limits_and_references_are_checked() -> None:
    body = onboarding()
    body["steps"] = []
    with pytest.raises(ValidationError):
        WorkflowCreateRequest.model_validate(body)
    body = onboarding()
    body["steps"][1]["input"]["value"] = {"ref": "somewhere else"}
    with pytest.raises(ValidationError, match="ref"):
        WorkflowCreateRequest.model_validate(body)
    body = onboarding()
    body["steps"][1]["config"]["operation"] = "reverse"
    with pytest.raises(ValidationError, match="operation"):
        WorkflowCreateRequest.model_validate(body)


def test_name_limits() -> None:
    body = onboarding()
    for bad in ("", "n" * 121):
        body["name"] = bad
        with pytest.raises(ValidationError, match="name"):
            WorkflowCreateRequest.model_validate(body)


def test_an_update_needs_at_least_one_field_and_sends_only_what_was_set() -> None:
    with pytest.raises(ValidationError, match="at least one field"):
        WorkflowUpdateRequest.model_validate({})
    assert WorkflowUpdateRequest(name="New name").to_json() == {"name": "New name"}


def test_a_run_request_sends_only_what_was_set_and_keeps_nulls_in_the_input() -> None:
    request = RunCreateRequest(input={"customer_name": "Alex", "note": None})
    assert request.to_json() == {"input": {"customer_name": "Alex", "note": None}}


def test_wait_is_only_allowed_for_sync_runs() -> None:
    with pytest.raises(ValidationError, match="sync"):
        RunCreateRequest(input={}, wait_timeout_seconds=5)
    with pytest.raises(ValidationError, match="sync"):
        RunCreateRequest(input={}, execution_mode="async", wait_timeout_seconds=5)
    ok = RunCreateRequest(input={}, execution_mode="sync", wait_timeout_seconds=5)
    assert ok.to_json() == {"input": {}, "execution_mode": "sync", "wait_timeout_seconds": 5}


@pytest.mark.parametrize("seconds", [0, 31, "5", True])
def test_wait_must_be_a_whole_number_from_1_to_30(seconds: Any) -> None:
    with pytest.raises(ValidationError):
        RunCreateRequest(input={}, execution_mode="sync", wait_timeout_seconds=seconds)
