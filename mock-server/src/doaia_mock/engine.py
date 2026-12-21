"""Running a workflow in the mock, and working out where a run is at a given moment.

Nothing here waits or sleeps. A run is planned once, when it is created: the plan says what each
step outputs, whether and where it fails, and how many seconds the run takes. After that, the
state of a run is a pure function of the plan, the cancellation (if any) and the current time.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from .clock import iso
from .http import JsonObject
from .scenarios import Scenario

QUEUE_SECONDS = 1.0
STEP_SECONDS = 1.0
CANCEL_SECONDS = 1.0
TIMEOUT_SECONDS = 600.0
DEFAULT_SUMMARY_WORDS = 30
RETENTION = timedelta(days=30)


class StepFailure(Exception):
    pass


@dataclass(frozen=True)
class ExecutionPlan:
    step_outputs: dict[str, JsonObject]
    result: JsonObject | None
    failed_step: str | None
    failed_index: int | None
    failure_message: str | None


# ---- running the steps


def _value(value: Any, run_input: JsonObject, outputs: dict[str, JsonObject]) -> str:
    if isinstance(value, str):
        return value
    parts = value["ref"].split(".")
    if parts[0] == "input":
        if parts[1] not in run_input:
            raise StepFailure(f"The input field '{parts[1]}' was not provided.")
        found: Any = run_input[parts[1]]
    else:
        found = outputs[parts[1]][parts[3]]
    return found if isinstance(found, str) else json.dumps(found)


def _run_step(
    step: JsonObject, run_input: JsonObject, outputs: dict[str, JsonObject]
) -> JsonObject:
    kind = step["type"]
    config: JsonObject = step.get("config", {})
    if kind == "ai.generate":
        prompt = _value(step["input"]["prompt"], run_input, outputs)
        instruction = config.get("instruction")
        return {"text": f"[mock] {instruction} {prompt}" if instruction else f"[mock] {prompt}"}
    if kind == "ai.summarize":
        words = _value(step["input"]["text"], run_input, outputs).split()
        limit = config.get("max_words", DEFAULT_SUMMARY_WORDS)
        return {"summary": "[mock] " + " ".join(words[:limit])}
    text = _value(step["input"]["value"], run_input, outputs)
    operation = config["operation"]
    changed = (
        text.upper()
        if operation == "uppercase"
        else text.lower()
        if operation == "lowercase"
        else text.strip()
    )
    return {"value": changed}


def plan_execution(
    steps: list[JsonObject], outputs: JsonObject, run_input: JsonObject, scenario: Scenario
) -> ExecutionPlan:
    done: dict[str, JsonObject] = {}
    for index, step in enumerate(steps):
        if scenario.fail_step == step["id"]:
            message = "The step failed, as the mock was told to."
            return ExecutionPlan(done, None, step["id"], index, message)
        try:
            done[step["id"]] = _run_step(step, run_input, done)
        except StepFailure as error:
            return ExecutionPlan(done, None, step["id"], index, str(error))
    try:
        result = {name: _value(ref, run_input, done) for name, ref in outputs.items()}
    except StepFailure as error:
        last = len(steps) - 1
        return ExecutionPlan(done, None, steps[last]["id"], last, str(error))
    return ExecutionPlan(done, result, None, None, None)


def timeline(plan: ExecutionPlan, step_count: int, scenario: Scenario) -> tuple[float, str]:
    """Return how many seconds after creation the run ends, and how: succeeded, failed or timeout."""
    if scenario.timeout:
        return QUEUE_SECONDS + TIMEOUT_SECONDS, "timeout"
    if plan.failed_index is not None:
        return QUEUE_SECONDS + (plan.failed_index + 1) * STEP_SECONDS, "failed"
    duration = step_count * STEP_SECONDS + scenario.slow_seconds
    if duration > TIMEOUT_SECONDS:
        return QUEUE_SECONDS + TIMEOUT_SECONDS, "timeout"
    return QUEUE_SECONDS + duration, "succeeded"


# ---- where is a run right now?


@dataclass
class RunState:
    """The parts of a run the state calculation needs."""

    created_at: datetime
    end_offset: float
    outcome: str
    failed_step: str | None
    failure_message: str | None
    cancel_requested_at: datetime | None


@dataclass(frozen=True)
class Evaluation:
    status: str
    started_at: datetime | None
    completed_at: datetime | None
    failure: JsonObject | None


def _failure(run: RunState) -> JsonObject | None:
    if run.outcome == "failed":
        return {"code": "STEP_FAILED", "message": run.failure_message, "step_id": run.failed_step}
    if run.outcome == "timeout":
        message = "The run took longer than 10 minutes."
        return {"code": "EXECUTION_TIMEOUT", "message": message, "step_id": None}
    return None


def evaluate(run: RunState, now: datetime) -> Evaluation:
    elapsed = (now - run.created_at).total_seconds()
    end = run.end_offset
    started = run.created_at + timedelta(seconds=QUEUE_SECONDS)
    if run.cancel_requested_at is not None:
        lands = (run.cancel_requested_at - run.created_at).total_seconds() + CANCEL_SECONDS
        if lands < end and elapsed >= lands:
            started_at = started if lands > QUEUE_SECONDS else None
            return Evaluation(
                "cancelled", started_at, run.created_at + timedelta(seconds=lands), None
            )
    if elapsed < QUEUE_SECONDS:
        return Evaluation("queued", None, None, None)
    if elapsed < end:
        return Evaluation("running", started, None, None)
    status = "succeeded" if run.outcome == "succeeded" else "failed"
    return Evaluation(status, started, run.created_at + timedelta(seconds=end), _failure(run))


def iso_or_none(value: datetime | None) -> str | None:
    return iso(value) if value is not None else None
