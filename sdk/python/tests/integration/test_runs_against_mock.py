from datetime import timedelta

import pytest

from doaia import (
    APIValidationError,
    InvalidStateError,
    NotFoundError,
    Run,
    RunNotCompletedError,
    RunWaitTimeoutError,
    RunWithResult,
)

from .support import INPUT, TEXT, create_onboarding, make_world, scenario


def test_an_async_run_is_queued_then_finishes_while_we_wait() -> None:
    world = make_world()
    client = world.client
    workflow = create_onboarding(client)
    run = client.runs.create(workflow.id, input=INPUT)
    assert type(run) is Run and run.status == "queued" and run.attempt == 1
    assert run.workflow_version == 1 and run.started_at is None

    finished = client.runs.wait(run.id)
    assert finished.status == "succeeded" and finished.failure is None
    assert (
        finished.completed_at is not None
        and finished.completed_at - finished.created_at == timedelta(seconds=3)
    )
    assert world.time.sleeps == [1.0, 1.0, 1.0]

    results = client.runs.results(run.id)
    assert results.result == {"welcome_message": TEXT}
    assert results.step_outputs["generate_welcome"] == {"text": TEXT}
    assert results.step_outputs["tidy_welcome"] == {"value": TEXT}


def test_a_sync_run_that_finishes_in_time_comes_back_with_its_result() -> None:
    world = make_world()
    workflow = create_onboarding(world.client)
    run = world.client.runs.create(workflow.id, input=INPUT, mode="sync")
    assert isinstance(run, RunWithResult) and run.status == "succeeded"
    assert run.result == {"welcome_message": TEXT}
    assert world.time.sleeps == []
    assert world.client.runs.get(run.id).status == "succeeded"
    assert world.client.runs.results(run.id).result == {"welcome_message": TEXT}


def test_a_sync_wait_that_runs_out_leaves_a_run_to_check_on() -> None:
    world = make_world()
    workflow = create_onboarding(world.client)
    slow, _ = world.connect(headers=scenario("slow=40"))
    run = slow.runs.create(workflow.id, input=INPUT, mode="sync")
    assert type(run) is Run and run.status == "running"
    with pytest.raises(RunNotCompletedError) as caught:
        world.client.runs.results(run.id)
    assert caught.value.status == 409 and caught.value.code == "RUN_NOT_COMPLETED"
    assert world.client.runs.wait(run.id, poll_interval=5).status == "succeeded"


def test_a_shorter_sync_wait_than_the_run_needs() -> None:
    world = make_world()
    workflow = create_onboarding(world.client)
    run = world.client.runs.create(workflow.id, input=INPUT, mode="sync", wait_timeout_seconds=2)
    assert type(run) is Run and run.status == "running"


def test_a_failed_run_can_be_inspected_and_retried_once() -> None:
    world = make_world()
    client = world.client
    workflow = create_onboarding(client)
    failing, _ = world.connect(headers=scenario("fail-step=tidy_welcome"))
    run = failing.runs.create(workflow.id, input=INPUT)

    failed = client.runs.wait(run.id)
    assert failed.status == "failed" and failed.failure is not None
    assert failed.failure.code == "STEP_FAILED" and failed.failure.step_id == "tidy_welcome"
    with pytest.raises(InvalidStateError):
        client.runs.results(run.id)

    again = client.runs.retry(run.id)
    assert again.id != run.id and again.attempt == 2 and again.original_run_id == run.id
    assert again.status == "queued" and again.workflow_version == run.workflow_version
    assert client.runs.wait(again.id).status == "succeeded"
    assert client.runs.get(run.id).status == "failed"

    with pytest.raises(InvalidStateError) as caught:
        client.runs.retry(run.id)
    assert "already retried" in caught.value.message
    with pytest.raises(InvalidStateError):
        client.runs.retry(again.id)


def test_a_run_can_be_cancelled_but_only_once_it_is_still_going() -> None:
    world = make_world()
    client = world.client
    workflow = create_onboarding(client)
    run = client.runs.create(workflow.id, input=INPUT)

    accepted = client.runs.cancel(run.id)
    assert accepted.cancel_requested_at is not None and accepted.status == "queued"
    assert client.runs.get(run.id).status == "queued"

    done = client.runs.wait(run.id)
    assert done.status == "cancelled" and done.started_at is None
    with pytest.raises(InvalidStateError):
        client.runs.results(run.id)
    with pytest.raises(InvalidStateError):
        client.runs.cancel(run.id)


def test_a_run_that_never_finishes_times_out_on_both_sides() -> None:
    world = make_world()
    client = world.client
    workflow = create_onboarding(client)
    stuck, _ = world.connect(headers=scenario("timeout"))
    run = stuck.runs.create(workflow.id, input=INPUT)

    with pytest.raises(RunWaitTimeoutError) as caught:
        client.runs.wait(run.id, timeout=5)
    assert caught.value.timeout == 5 and caught.value.run is not None
    assert caught.value.run.status == "running"

    ended = client.runs.wait(run.id, timeout=700, poll_interval=60)
    assert ended.status == "failed" and ended.failure is not None
    assert ended.failure.code == "EXECUTION_TIMEOUT" and ended.failure.step_id is None


def test_run_input_is_checked_by_the_server() -> None:
    world = make_world()
    client = world.client
    workflow = create_onboarding(client)
    with pytest.raises(APIValidationError) as missing:
        client.runs.create(workflow.id, input={})
    assert [d.field for d in missing.value.details] == ["input.customer_name"]
    with pytest.raises(APIValidationError) as wrong_type:
        client.runs.create(workflow.id, input={"customer_name": 7})
    assert [d.field for d in wrong_type.value.details] == ["input.customer_name"]


def test_runs_need_a_workflow_that_exists_and_is_active() -> None:
    world = make_world()
    client = world.client
    with pytest.raises(NotFoundError):
        client.runs.create("wf_missing", input=INPUT)
    workflow = create_onboarding(client)
    client.workflows.archive(workflow.id)
    with pytest.raises(InvalidStateError):
        client.runs.create(workflow.id, input=INPUT)


def test_create_and_wait_does_both() -> None:
    world = make_world()
    workflow = create_onboarding(world.client)
    run = world.client.runs.create_and_wait(workflow.id, input=INPUT)
    assert run.status == "succeeded"
    assert world.client.runs.results(run.id).result == {"welcome_message": TEXT}


def test_a_run_keeps_the_workflow_version_it_started_with() -> None:
    world = make_world()
    client = world.client
    workflow = create_onboarding(client)
    first = client.runs.create(workflow.id, input=INPUT)
    client.workflows.update(workflow.id, name="Edited")
    second = client.runs.create(workflow.id, input=INPUT)
    assert (first.workflow_version, second.workflow_version) == (1, 2)


def test_run_history_can_be_listed_filtered_and_paged() -> None:
    world = make_world()
    client = world.client
    workflow = create_onboarding(client)
    other = create_onboarding(client, name="Another")
    early = [client.runs.create(workflow.id, input=INPUT).id for _ in range(3)]
    world.clock.advance(3600)
    cutoff = world.clock.now() - timedelta(minutes=30)
    late = [client.runs.create(workflow.id, input=INPUT).id for _ in range(2)]
    elsewhere = client.runs.create(other.id, input=INPUT).id

    everything = [r.id for r in client.runs.list_all(page_size=2)]
    assert everything == [elsewhere, *late[::-1], *early[::-1]]
    assert [r.id for r in client.runs.list_all(status="succeeded")] == early[::-1]
    assert {r.id for r in client.runs.list_all(status="queued")} == {*late, elsewhere}
    assert [r.id for r in client.runs.list_all(workflow_id=other.id)] == [elsewhere]
    assert [r.id for r in client.runs.list_all(created_after=cutoff)] == [elsewhere, *late[::-1]]
    assert [r.id for r in client.workflows.runs_all(workflow.id, page_size=2)] == [
        *late[::-1],
        *early[::-1],
    ]
    assert len(client.workflows.runs(workflow.id, limit=2).data) == 2


def test_runs_are_forgotten_after_30_days() -> None:
    world = make_world()
    workflow = create_onboarding(world.client)
    run = world.client.runs.create(workflow.id, input=INPUT)
    world.clock.advance(30 * 86400 - 1)
    assert world.client.runs.get(run.id).status == "succeeded"
    world.clock.advance(1)
    with pytest.raises(NotFoundError):
        world.client.runs.get(run.id)
    assert list(world.client.runs.list_all()) == []
