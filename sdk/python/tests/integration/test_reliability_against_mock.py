import pytest

from doaia import (
    DoaiaTimeoutError,
    IdempotencyConflictError,
    RateLimitError,
    ServerError,
)

from .support import INPUT, World, create_onboarding, make_world


def run_ids(world: World) -> list[str]:
    return [run.id for run in world.client.runs.list_all()]


def test_a_lost_response_to_run_creation_is_retried_without_a_second_run() -> None:
    world = make_world()
    workflow = create_onboarding(world.client)
    flaky, transport = world.connect(lose_responses=1)
    run = flaky.runs.create(workflow.id, input=INPUT)

    posts = transport.posts()
    assert len(posts) == 2
    assert posts[0].headers["idempotency-key"] == posts[1].headers["idempotency-key"]
    assert run_ids(world) == [run.id]
    assert len(world.time.sleeps) == 1


def test_a_lost_response_to_workflow_creation_is_not_retried() -> None:
    world = make_world()
    flaky, transport = world.connect(lose_responses=1)
    with pytest.raises(DoaiaTimeoutError):
        create_onboarding(flaky)
    assert len(transport.posts()) == 1 and world.time.sleeps == []
    # The server did create it. This is why the SDK won't repeat the request for you.
    assert len(world.client.workflows.list(type="custom").data) == 1


def test_your_own_key_makes_a_repeat_call_safe() -> None:
    world = make_world()
    workflow = create_onboarding(world.client)
    first = world.client.runs.create(workflow.id, input=INPUT, idempotency_key="order-1001")
    again = world.client.runs.create(workflow.id, input=INPUT, idempotency_key="order-1001")
    assert first.id == again.id and run_ids(world) == [first.id]


def test_the_same_key_with_different_input_is_a_conflict() -> None:
    world = make_world()
    workflow = create_onboarding(world.client)
    world.client.runs.create(workflow.id, input=INPUT, idempotency_key="order-1001")
    with pytest.raises(IdempotencyConflictError) as caught:
        world.client.runs.create(
            workflow.id, input={"customer_name": "Sam"}, idempotency_key="order-1001"
        )
    assert caught.value.status == 409 and caught.value.code == "IDEMPOTENCY_CONFLICT"
    assert len(run_ids(world)) == 1


def test_a_key_that_is_still_in_progress_is_reported_and_not_used_up() -> None:
    world = make_world()
    workflow = create_onboarding(world.client)
    world.api.arm_failures("idempotency-in-progress", 1)
    with pytest.raises(IdempotencyConflictError) as caught:
        world.client.runs.create(workflow.id, input=INPUT, idempotency_key="order-2002")
    assert "still being processed" in caught.value.message and run_ids(world) == []
    assert (
        world.client.runs.create(workflow.id, input=INPUT, idempotency_key="order-2002").status
        == "queued"
    )


def test_a_rate_limited_workflow_creation_waits_as_told_and_succeeds() -> None:
    world = make_world()
    world.api.arm_failures("rate-limit", 1)
    created = create_onboarding(world.client)
    assert world.time.sleeps == [1.0]
    assert [w.id for w in world.client.workflows.list(type="custom").data] == [created.id]


def test_a_busy_server_is_retried_for_reads() -> None:
    world = make_world()
    world.api.arm_failures("unavailable", 1)
    page = world.client.workflows.list()
    assert len(page.data) == 3 and len(world.transport.requests) == 2
    assert len(world.time.sleeps) == 1 and 0.25 <= world.time.sleeps[0] <= 0.5


def test_a_server_error_on_a_mutation_is_not_retried() -> None:
    world = make_world()
    world.api.arm_failures("server-error", 1)
    with pytest.raises(ServerError) as caught:
        create_onboarding(world.client)
    assert caught.value.status == 500 and len(world.transport.posts()) == 1
    assert world.time.sleeps == []
    assert create_onboarding(world.client).status == "active"


def test_retries_run_out_and_the_last_error_carries_the_servers_hints() -> None:
    world = make_world()
    world.api.arm_failures("rate-limit", 5)
    with pytest.raises(RateLimitError) as caught:
        world.client.workflows.get("wf_trim_text")
    error = caught.value
    assert error.retry_after == 1.0 and error.headers["x-ratelimit-limit"] == "60"
    assert len(world.transport.requests) == 3 and world.time.sleeps == [1.0, 1.0]


def test_a_longer_wait_than_the_time_budget_gives_up_at_once() -> None:
    world = make_world()
    world.api.arm_failures("rate-limit", 1)
    impatient, transport = world.connect(max_retry_seconds=0.5)
    with pytest.raises(RateLimitError):
        impatient.workflows.list()
    assert len(transport.requests) == 1 and world.time.sleeps == []
