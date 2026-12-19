"""In-memory storage for runs and for idempotency keys."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from .clock import Clock, iso
from .engine import RETENTION, Evaluation, ExecutionPlan, RunState, evaluate, iso_or_none
from .http import JsonObject
from .ids import Sequence

IDEMPOTENCY_WINDOW = timedelta(hours=24)


@dataclass
class RunRecord:
    id: str
    seq: int
    workflow_id: str
    workflow_version: int
    execution_mode: str
    attempt: int
    original_run_id: str | None
    created_at: datetime
    run_input: JsonObject
    plan: ExecutionPlan
    end_offset: float
    outcome: str
    # A synchronous request "waits" without the shared clock moving. The run is never looked at
    # earlier than this moment, so a later GET agrees with what the request returned.
    floor: datetime
    cancel_requested_at: datetime | None = None
    retried: bool = False

    def state(self) -> RunState:
        return RunState(
            created_at=self.created_at,
            end_offset=self.end_offset,
            outcome=self.outcome,
            failed_step=self.plan.failed_step,
            failure_message=self.plan.failure_message,
            cancel_requested_at=self.cancel_requested_at,
        )

    def view_time(self, now: datetime) -> datetime:
        return max(now, self.floor)

    def evaluate(self, now: datetime) -> Evaluation:
        return evaluate(self.state(), self.view_time(now))

    def expired(self, now: datetime) -> bool:
        return self.view_time(now) - self.created_at >= RETENTION

    def to_json(self, now: datetime) -> JsonObject:
        found = self.evaluate(now)
        return {
            "id": self.id,
            "workflow_id": self.workflow_id,
            "workflow_version": self.workflow_version,
            "status": found.status,
            "execution_mode": self.execution_mode,
            "attempt": self.attempt,
            "original_run_id": self.original_run_id,
            "created_at": iso(self.created_at),
            "started_at": iso_or_none(found.started_at),
            "completed_at": iso_or_none(found.completed_at),
            "cancel_requested_at": iso_or_none(self.cancel_requested_at),
            "failure": found.failure,
        }


class RunStore:
    def __init__(self, clock: Clock, ids: Sequence) -> None:
        self._clock = clock
        self._ids = ids
        self._runs: dict[str, RunRecord] = {}
        self._seq = 0

    def create(
        self,
        *,
        workflow_id: str,
        workflow_version: int,
        execution_mode: str,
        attempt: int,
        original_run_id: str | None,
        run_input: JsonObject,
        plan: ExecutionPlan,
        end_offset: float,
        outcome: str,
        wait_seconds: float,
    ) -> RunRecord:
        self._seq += 1
        now = self._clock.now()
        record = RunRecord(
            id=self._ids.next("run"),
            seq=self._seq,
            workflow_id=workflow_id,
            workflow_version=workflow_version,
            execution_mode=execution_mode,
            attempt=attempt,
            original_run_id=original_run_id,
            created_at=now,
            run_input=run_input,
            plan=plan,
            end_offset=end_offset,
            outcome=outcome,
            floor=now + timedelta(seconds=wait_seconds),
        )
        self._runs[record.id] = record
        return record

    def get(self, run_id: str) -> RunRecord | None:
        return self._runs.get(run_id)

    def visible(self) -> list[RunRecord]:
        """Runs that haven't passed the retention period, newest first."""
        now = self._clock.now()
        found = [run for run in self._runs.values() if not run.expired(now)]
        return sorted(found, key=lambda run: run.seq, reverse=True)


@dataclass
class IdempotencyEntry:
    fingerprint: str
    status: int
    body: Any
    created_at: datetime


class IdempotencyStore:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._entries: dict[str, IdempotencyEntry] = {}

    def lookup(self, key: str) -> IdempotencyEntry | None:
        entry = self._entries.get(key)
        if entry is not None and self._clock.now() - entry.created_at >= IDEMPOTENCY_WINDOW:
            del self._entries[key]
            return None
        return entry

    def remember(self, key: str, fingerprint: str, status: int, body: Any) -> None:
        self._entries[key] = IdempotencyEntry(fingerprint, status, body, self._clock.now())
