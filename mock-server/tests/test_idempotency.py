from doaia_mock.api import MockApi

from .helpers import call, error_code, make_world, new_workflow, start

KEY = {"Idempotency-Key": "onboarding-001"}


def run_count(api: MockApi) -> int:
    return len(call(api, "GET", "/v1/runs").body["data"])


def test_same_key_and_same_request_replays_the_original_response() -> None:
    api, _ = make_world()
    workflow = new_workflow(api)
    first = start(api, workflow, KEY)
    second = start(api, workflow, KEY)
    assert first.status == second.status == 202
    assert second.body == first.body
    assert second.headers == {"Idempotent-Replayed": "true"} and first.headers == {}
    assert run_count(api) == 1


def test_replay_of_a_sync_run_returns_the_same_result() -> None:
    api, _ = make_world()
    workflow = new_workflow(api)
    first = start(api, workflow, KEY, execution_mode="sync")
    second = start(api, workflow, KEY, execution_mode="sync")
    assert first.status == second.status == 200 and second.body == first.body
    assert "result" in second.body


def test_the_replay_ignores_how_the_body_keys_are_ordered() -> None:
    api, _ = make_world()
    workflow = new_workflow(api)
    path = f"/v1/workflows/{workflow}/runs"
    first = call(
        api,
        "POST",
        path,
        {"input": {"customer_name": "Alex"}, "execution_mode": "async"},
        headers=KEY,
    )
    second = call(
        api,
        "POST",
        path,
        {"execution_mode": "async", "input": {"customer_name": "Alex"}},
        headers=KEY,
    )
    assert second.body == first.body and second.headers


def test_same_key_with_a_different_request_conflicts() -> None:
    api, _ = make_world()
    workflow = new_workflow(api)
    start(api, workflow, KEY)
    response = call(
        api,
        "POST",
        f"/v1/workflows/{workflow}/runs",
        {"input": {"customer_name": "Sam"}},
        headers=KEY,
    )
    assert response.status == 409 and error_code(response) == "IDEMPOTENCY_CONFLICT"
    assert "different request" in response.body["error"]["message"]
    assert run_count(api) == 1


def test_a_key_used_for_another_workflow_conflicts() -> None:
    api, _ = make_world()
    start(api, new_workflow(api), KEY)
    other = new_workflow(api)
    response = start(api, other, KEY)
    assert response.status == 409 and error_code(response) == "IDEMPOTENCY_CONFLICT"


def test_keys_expire_after_24_hours() -> None:
    api, clock = make_world()
    workflow = new_workflow(api)
    first = start(api, workflow, KEY)
    clock.advance(24 * 3600 - 1)
    assert start(api, workflow, KEY).body["id"] == first.body["id"]
    clock.advance(1)
    fresh = start(api, workflow, KEY)
    assert fresh.status == 202 and fresh.body["id"] != first.body["id"] and not fresh.headers


def test_without_a_key_every_request_makes_a_run() -> None:
    api, _ = make_world()
    workflow = new_workflow(api)
    ids = {start(api, workflow).body["id"] for _ in range(3)}
    assert len(ids) == 3


def test_key_length_limits() -> None:
    api, _ = make_world()
    workflow = new_workflow(api)
    assert start(api, workflow, {"Idempotency-Key": "k" * 255}).status == 202
    for key in ("", "k" * 256):
        response = start(api, workflow, {"Idempotency-Key": key})
        assert response.status == 400 and error_code(response) == "INVALID_REQUEST"


def test_second_request_while_the_first_is_in_progress() -> None:
    api, _ = make_world(enable_test_controls=True)
    workflow = new_workflow(api)
    call(api, "POST", "/__mock/scenario", {"kind": "idempotency-in-progress", "count": 1})
    response = start(api, workflow, KEY)
    assert response.status == 409 and error_code(response) == "IDEMPOTENCY_CONFLICT"
    assert "still being processed" in response.body["error"]["message"]
    assert run_count(api) == 0
    assert start(api, workflow, KEY).status == 202
    assert run_count(api) == 1


def test_a_failed_request_does_not_use_up_the_key() -> None:
    api, _ = make_world()
    workflow = new_workflow(api)
    bad = call(api, "POST", f"/v1/workflows/{workflow}/runs", {"input": {}}, headers=KEY)
    assert bad.status == 422
    assert start(api, workflow, KEY).status == 202
