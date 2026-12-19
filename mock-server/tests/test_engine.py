from datetime import UTC, datetime, timedelta
from typing import Any

from doaia_mock.engine import (
    CANCEL_SECONDS,
    ExecutionPlan,
    RunState,
    evaluate,
    plan_execution,
    timeline,
)
from doaia_mock.scenarios import Scenario, parse_scenario

from .helpers import onboarding

T0 = datetime(2026, 1, 2, tzinfo=UTC)
OK = Scenario()


def run_onboarding(run_input: dict[str, Any], scenario: Scenario = OK) -> ExecutionPlan:
    definition = onboarding()
    return plan_execution(definition["steps"], definition["outputs"], run_input, scenario)


def test_each_step_type_produces_marked_mock_output() -> None:
    steps = [
        {"id": "g", "type": "ai.generate", "input": {"prompt": "hi"}},
        {
            "id": "s",
            "type": "ai.summarize",
            "input": {"text": "one two three four"},
            "config": {"max_words": 2},
        },
        {
            "id": "u",
            "type": "data.transform",
            "input": {"value": " MiXed "},
            "config": {"operation": "uppercase"},
        },
        {
            "id": "l",
            "type": "data.transform",
            "input": {"value": " MiXed "},
            "config": {"operation": "lowercase"},
        },
        {
            "id": "t",
            "type": "data.transform",
            "input": {"value": " MiXed "},
            "config": {"operation": "trim"},
        },
    ]
    outputs = {"all": {"ref": "steps.t.output.value"}}
    plan = plan_execution(steps, outputs, {}, OK)
    assert plan.step_outputs["g"] == {"text": "[mock] hi"}
    assert plan.step_outputs["s"] == {"summary": "[mock] one two"}
    assert plan.step_outputs["u"] == {"value": " MIXED "}
    assert plan.step_outputs["l"] == {"value": " mixed "}
    assert plan.step_outputs["t"] == {"value": "MiXed"}
    assert plan.result == {"all": "MiXed"}


def test_summary_defaults_to_thirty_words() -> None:
    steps = [{"id": "s", "type": "ai.summarize", "input": {"text": " ".join(["w"] * 50)}}]
    plan = plan_execution(steps, {"o": {"ref": "steps.s.output.summary"}}, {}, OK)
    assert plan.step_outputs["s"]["summary"].count("w") == 30


def test_steps_can_use_earlier_outputs_and_input() -> None:
    plan = run_onboarding({"customer_name": "Alex"})
    assert (
        plan.step_outputs["generate_welcome"]["text"]
        == "[mock] Write a two-sentence welcome message. Alex"
    )
    assert plan.result == {"welcome_message": "[mock] Write a two-sentence welcome message. Alex"}
    assert plan.failed_step is None


def test_non_string_input_is_passed_on_as_json() -> None:
    steps = [{"id": "g", "type": "ai.generate", "input": {"prompt": {"ref": "input.count"}}}]
    plan = plan_execution(steps, {"o": {"ref": "steps.g.output.text"}}, {"count": 3}, OK)
    assert plan.result == {"o": "[mock] 3"}


def test_a_missing_optional_input_fails_the_step() -> None:
    plan = run_onboarding({})
    assert plan.failed_step == "generate_welcome" and plan.failed_index == 0
    assert plan.result is None and "customer_name" in str(plan.failure_message)


def test_the_scenario_can_fail_a_chosen_step() -> None:
    plan = run_onboarding({"customer_name": "Alex"}, Scenario(fail_step="tidy_welcome"))
    assert plan.failed_step == "tidy_welcome" and plan.failed_index == 1
    assert "generate_welcome" in plan.step_outputs and "tidy_welcome" not in plan.step_outputs


def test_timeline_for_each_kind_of_ending() -> None:
    ok = run_onboarding({"customer_name": "Alex"})
    assert timeline(ok, 2, OK) == (3.0, "succeeded")
    assert timeline(ok, 2, Scenario(slow_seconds=10)) == (13.0, "succeeded")
    assert timeline(ok, 2, Scenario(timeout=True)) == (601.0, "timeout")
    assert timeline(ok, 2, Scenario(slow_seconds=700)) == (601.0, "timeout")
    failed = run_onboarding({"customer_name": "Alex"}, Scenario(fail_step="generate_welcome"))
    assert timeline(failed, 2, Scenario(fail_step="generate_welcome")) == (2.0, "failed")


def state(
    end: float = 3.0, outcome: str = "succeeded", cancel_after: float | None = None
) -> RunState:
    return RunState(
        created_at=T0,
        end_offset=end,
        outcome=outcome,
        failed_step="b" if outcome == "failed" else None,
        failure_message="boom" if outcome == "failed" else None,
        cancel_requested_at=None if cancel_after is None else T0 + timedelta(seconds=cancel_after),
    )


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def test_a_run_moves_from_queued_to_running_to_done() -> None:
    assert evaluate(state(), at(0)).status == "queued"
    assert evaluate(state(), at(0.99)).status == "queued"
    running = evaluate(state(), at(1))
    assert (
        running.status == "running" and running.started_at == at(1) and running.completed_at is None
    )
    done = evaluate(state(), at(3))
    assert done.status == "succeeded" and done.completed_at == at(3) and done.failure is None


def test_failed_and_timed_out_runs_carry_a_failure() -> None:
    failed = evaluate(state(3, "failed"), at(5))
    assert failed.status == "failed" and failed.failure == {
        "code": "STEP_FAILED",
        "message": "boom",
        "step_id": "b",
    }
    timed_out = evaluate(state(601, "timeout"), at(700))
    assert timed_out.failure is not None and timed_out.failure["code"] == "EXECUTION_TIMEOUT"
    assert timed_out.failure["step_id"] is None


def test_cancelling_a_queued_run_never_starts_it() -> None:
    pending = evaluate(state(cancel_after=0), at(0.5))
    assert pending.status == "queued"
    final = evaluate(state(cancel_after=0), at(CANCEL_SECONDS))
    assert final.status == "cancelled" and final.started_at is None and final.completed_at == at(1)


def test_cancelling_a_running_run() -> None:
    assert evaluate(state(cancel_after=1.5), at(2)).status == "running"
    final = evaluate(state(cancel_after=1.5), at(2.5))
    assert (
        final.status == "cancelled" and final.started_at == at(1) and final.completed_at == at(2.5)
    )


def test_a_run_that_finishes_first_is_not_cancelled() -> None:
    assert evaluate(state(cancel_after=2.5), at(10)).status == "succeeded"
    assert evaluate(state(3, "failed", cancel_after=2.5), at(10)).status == "failed"


def test_scenario_header_parsing() -> None:
    steps = ["a", "b"]
    assert parse_scenario(None, steps) == Scenario()
    assert parse_scenario("fail-step=b, slow=2.5", steps) == Scenario(
        fail_step="b", slow_seconds=2.5
    )
    assert parse_scenario("timeout", steps).timeout is True
    for bad in ("fail-step=zzz", "slow=abc", "slow=-1", "explode", "fail-step="):
        try:
            parse_scenario(bad, steps)
        except Exception as error:
            assert getattr(error, "status", None) == 400, bad
        else:
            raise AssertionError(f"{bad!r} should be refused")
