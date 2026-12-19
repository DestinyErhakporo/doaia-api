from .helpers import (
    call,
    error_code,
    fields,
    get_run,
    make_world,
    new_workflow,
    scenario,
    start,
)

WELCOME = "[mock] Write a two-sentence welcome message. Alex"


# ---- starting a run


def test_async_run_is_accepted_and_queued() -> None:
    api, _ = make_world()
    response = start(api, new_workflow(api))
    assert response.status == 202
    body = response.body
    assert body["status"] == "queued" and body["execution_mode"] == "async" and body["attempt"] == 1
    assert (
        body["original_run_id"] is None
        and body["started_at"] is None
        and body["completed_at"] is None
    )
    assert body["cancel_requested_at"] is None and body["failure"] is None
    assert body["workflow_version"] == 1 and body["id"].startswith("run_")
    assert "result" not in body


def test_a_run_moves_through_its_states_as_time_passes() -> None:
    api, clock = make_world()
    run_id = start(api, new_workflow(api)).body["id"]
    assert get_run(api, run_id)["status"] == "queued"
    clock.advance(1)
    running = get_run(api, run_id)
    assert running["status"] == "running" and running["started_at"] is not None
    clock.advance(2)
    done = get_run(api, run_id)
    assert done["status"] == "succeeded" and done["completed_at"] == "2026-01-02T00:00:03Z"


def test_runs_of_predefined_workflows_work_too() -> None:
    api, clock = make_world()
    response = call(api, "POST", "/v1/workflows/wf_trim_text/runs", {"input": {"text": "  hi  "}})
    clock.advance(5)
    results = call(api, "GET", f"/v1/runs/{response.body['id']}/results")
    assert results.body["result"] == {"text": "hi"}


# ---- sync runs


def test_sync_run_that_finishes_in_time_returns_200_with_the_result() -> None:
    api, _ = make_world()
    response = start(api, new_workflow(api), execution_mode="sync")
    assert response.status == 200
    assert response.body["status"] == "succeeded" and response.body["execution_mode"] == "sync"
    assert response.body["result"] == {"welcome_message": WELCOME}
    assert response.body["completed_at"] == "2026-01-02T00:00:03Z"


def test_sync_run_is_consistent_with_a_get_right_after() -> None:
    api, _ = make_world()
    response = start(api, new_workflow(api), execution_mode="sync")
    run_id = response.body["id"]
    assert get_run(api, run_id)["status"] == "succeeded"
    assert call(api, "GET", f"/v1/runs/{run_id}/results").status == 200


def test_sync_wait_that_runs_out_returns_202_with_the_same_run() -> None:
    api, clock = make_world(enable_test_controls=True)
    workflow = new_workflow(api)
    response = start(api, workflow, scenario("slow=40"), execution_mode="sync")
    assert response.status == 202 and response.body["status"] == "running"
    assert "result" not in response.body
    run_id = response.body["id"]
    assert call(api, "GET", f"/v1/runs/{run_id}/results").status == 409
    clock.advance(60)
    assert get_run(api, run_id)["status"] == "succeeded"


def test_sync_wait_boundaries() -> None:
    api, _ = make_world()
    workflow = new_workflow(api)
    exact = start(api, workflow, execution_mode="sync", wait_timeout_seconds=3)
    short = start(api, workflow, execution_mode="sync", wait_timeout_seconds=2)
    assert exact.status == 200 and short.status == 202 and short.body["status"] == "running"


def test_a_failed_sync_run_still_returns_200() -> None:
    api, _ = make_world(enable_test_controls=True)
    response = start(
        api, new_workflow(api), scenario("fail-step=tidy_welcome"), execution_mode="sync"
    )
    assert response.status == 200 and response.body["status"] == "failed"
    assert response.body["result"] is None
    assert (
        response.body["failure"]["code"] == "STEP_FAILED"
        and response.body["failure"]["step_id"] == "tidy_welcome"
    )


# ---- results


def test_results_when_the_run_has_succeeded() -> None:
    api, clock = make_world()
    run_id = start(api, new_workflow(api)).body["id"]
    clock.advance(3)
    response = call(api, "GET", f"/v1/runs/{run_id}/results")
    assert response.status == 200
    assert set(response.body) == {"run_id", "status", "result", "step_outputs", "completed_at"}
    assert response.body["status"] == "succeeded" and response.body["run_id"] == run_id
    assert response.body["step_outputs"]["generate_welcome"] == {"text": WELCOME}
    assert response.body["step_outputs"]["tidy_welcome"] == {"value": WELCOME}


def test_results_before_the_run_is_done() -> None:
    api, clock = make_world()
    run_id = start(api, new_workflow(api)).body["id"]
    for seconds in (0, 1):
        clock.advance(seconds)
        response = call(api, "GET", f"/v1/runs/{run_id}/results")
        assert response.status == 409 and error_code(response) == "RUN_NOT_COMPLETED"


def test_results_after_a_failure_or_cancellation() -> None:
    api, clock = make_world(enable_test_controls=True)
    workflow = new_workflow(api)
    failed = start(api, workflow, scenario("fail-step=generate_welcome")).body["id"]
    cancelled = start(api, workflow).body["id"]
    call(api, "POST", f"/v1/runs/{cancelled}/cancel")
    clock.advance(5)
    for run_id in (failed, cancelled):
        response = call(api, "GET", f"/v1/runs/{run_id}/results")
        assert response.status == 409 and error_code(response) == "INVALID_STATE"


def test_failure_details_on_the_run() -> None:
    api, clock = make_world(enable_test_controls=True)
    run_id = start(api, new_workflow(api), scenario("fail-step=generate_welcome")).body["id"]
    clock.advance(2)
    run = get_run(api, run_id)
    assert run["status"] == "failed" and run["completed_at"] == "2026-01-02T00:00:02Z"
    assert run["failure"] == {
        "code": "STEP_FAILED",
        "message": "The step failed, as the mock was told to.",
        "step_id": "generate_welcome",
    }


def test_a_run_that_times_out() -> None:
    api, clock = make_world(enable_test_controls=True)
    run_id = start(api, new_workflow(api), scenario("timeout")).body["id"]
    clock.advance(600)
    assert get_run(api, run_id)["status"] == "running"
    clock.advance(1)
    run = get_run(api, run_id)
    assert run["status"] == "failed" and run["failure"]["code"] == "EXECUTION_TIMEOUT"
    assert run["failure"]["step_id"] is None


def test_missing_optional_input_fails_the_run_not_the_request() -> None:
    api, clock = make_world()
    definition = {
        "name": "Optional input",
        "input_schema": {"type": "object", "properties": {"who": {"type": "string"}}},
        "steps": [{"id": "g", "type": "ai.generate", "input": {"prompt": {"ref": "input.who"}}}],
        "outputs": {"text": {"ref": "steps.g.output.text"}},
    }
    workflow = call(api, "POST", "/v1/workflows", definition).body["id"]
    run_id = call(api, "POST", f"/v1/workflows/{workflow}/runs", {"input": {}}).body["id"]
    clock.advance(5)
    run = get_run(api, run_id)
    assert run["status"] == "failed" and "who" in run["failure"]["message"]


# ---- bad requests


def test_run_body_problems_are_400() -> None:
    api, _ = make_world()
    workflow = new_workflow(api)
    path = f"/v1/workflows/{workflow}/runs"
    bad_bodies = [
        b"{nope",
        [1],
        {},
        {"input": "text"},
        {"input": {}, "extra": 1},
        {"input": {}, "execution_mode": "later"},
        {"input": {}, "wait_timeout_seconds": 5},
        {"input": {}, "execution_mode": "async", "wait_timeout_seconds": 5},
        {"input": {}, "execution_mode": "sync", "wait_timeout_seconds": 0},
        {"input": {}, "execution_mode": "sync", "wait_timeout_seconds": 31},
        {"input": {}, "execution_mode": "sync", "wait_timeout_seconds": "5"},
        {"input": {}, "execution_mode": "sync", "wait_timeout_seconds": True},
    ]
    for body in bad_bodies:
        response = call(api, "POST", path, body)
        assert response.status == 400 and error_code(response) == "INVALID_REQUEST", body


def test_run_input_that_breaks_the_schema_is_422() -> None:
    api, _ = make_world()
    workflow = new_workflow(api)
    missing = call(api, "POST", f"/v1/workflows/{workflow}/runs", {"input": {}})
    assert missing.status == 422 and error_code(missing) == "VALIDATION_ERROR"
    assert fields(missing) == ["input.customer_name"]
    wrong_type = call(
        api, "POST", f"/v1/workflows/{workflow}/runs", {"input": {"customer_name": 7}}
    )
    assert wrong_type.status == 422 and fields(wrong_type) == ["input.customer_name"]


def test_oversized_run_body_is_413() -> None:
    api, _ = make_world()
    response = call(api, "POST", f"/v1/workflows/{new_workflow(api)}/runs", b"x" * (256 * 1024 + 1))
    assert response.status == 413 and error_code(response) == "REQUEST_TOO_LARGE"


def test_unknown_workflow_run_ids_and_paths_are_404() -> None:
    api, _ = make_world()
    assert start(api, "wf_missing").status == 404
    for path in ("/v1/runs/run_missing", "/v1/runs/nope", "/v1/runs/run_missing/results"):
        assert call(api, "GET", path).status == 404, path
    for action in ("cancel", "retry"):
        assert call(api, "POST", f"/v1/runs/run_missing/{action}").status == 404


def test_archived_workflows_cannot_start_runs_but_keep_their_history() -> None:
    api, _ = make_world()
    workflow = new_workflow(api)
    run_id = start(api, workflow).body["id"]
    call(api, "DELETE", f"/v1/workflows/{workflow}")
    refused = start(api, workflow)
    assert refused.status == 409 and error_code(refused) == "INVALID_STATE"
    assert get_run(api, run_id)["id"] == run_id
    history = call(api, "GET", f"/v1/workflows/{workflow}/runs")
    assert history.status == 200 and [r["id"] for r in history.body["data"]] == [run_id]


def test_runs_keep_the_workflow_version_they_started_with() -> None:
    api, clock = make_world()
    workflow = new_workflow(api)
    first = start(api, workflow).body["id"]
    call(api, "PATCH", f"/v1/workflows/{workflow}", {"name": "Renamed"})
    second = start(api, workflow).body["id"]
    clock.advance(5)
    assert get_run(api, first)["workflow_version"] == 1
    assert get_run(api, second)["workflow_version"] == 2


def test_scenario_header_is_ignored_unless_test_controls_are_on() -> None:
    api, clock = make_world()
    run_id = start(api, new_workflow(api), scenario("fail-step=tidy_welcome")).body["id"]
    clock.advance(5)
    assert get_run(api, run_id)["status"] == "succeeded"


def test_bad_scenario_header_is_400_when_controls_are_on() -> None:
    api, _ = make_world(enable_test_controls=True)
    response = start(api, new_workflow(api), scenario("fail-step=nope"))
    assert response.status == 400 and fields(response) == ["X-Mock-Scenario"]
