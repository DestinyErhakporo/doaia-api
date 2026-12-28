"""Run operations."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from .._http import HttpTransport
from ..models.runs import (
    ExecutionMode,
    Run,
    RunCreateRequest,
    RunList,
    RunResult,
    RunStatus,
    RunWithResult,
)
from ._util import path_id, query

RUNS = "/v1/runs"


class RunsResource:
    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def create(
        self,
        workflow_id: str,
        *,
        input: Mapping[str, Any],
        mode: ExecutionMode | None = None,
        wait_timeout_seconds: int | None = None,
        idempotency_key: str | None = None,
    ) -> Run:
        """Start a run.

        The default is an asynchronous run: you get the run back in the `queued` state and check on
        it later. With `mode="sync"` the server waits up to `wait_timeout_seconds` (1 to 30). If the
        run finishes in time you get a `RunWithResult`, otherwise a plain `Run` to check on.
        """
        payload: dict[str, Any] = {"input": dict(input)}
        if mode is not None:
            payload["execution_mode"] = mode
        if wait_timeout_seconds is not None:
            payload["wait_timeout_seconds"] = wait_timeout_seconds
        body = RunCreateRequest.model_validate(payload).to_json()
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key is not None else None
        response = self._http.request(
            "POST", path_id("/v1/workflows", workflow_id, "/runs"), json=body, headers=headers
        )
        if response.status == 200:
            return RunWithResult.model_validate(response.body)
        return Run.model_validate(response.body)

    def get(self, run_id: str) -> Run:
        response = self._http.request("GET", path_id(RUNS, run_id))
        return Run.model_validate(response.body)

    def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        status: RunStatus | None = None,
        workflow_id: str | None = None,
        created_after: datetime | str | None = None,
        created_before: datetime | str | None = None,
    ) -> RunList:
        """One page of runs across your account, newest first."""
        params = query(
            limit=limit,
            cursor=cursor,
            status=status,
            workflow_id=workflow_id,
            created_after=created_after,
            created_before=created_before,
        )
        response = self._http.request("GET", RUNS, params=params)
        return RunList.model_validate(response.body)

    def results(self, run_id: str) -> RunResult:
        """The final result of a run that succeeded. Raises `RunNotCompletedError` if it hasn't
        finished, and `InvalidStateError` if it failed or was cancelled."""
        response = self._http.request("GET", path_id(RUNS, run_id, "/results"))
        return RunResult.model_validate(response.body)

    def cancel(self, run_id: str) -> Run:
        """Ask for a run to be cancelled. The answer means the request was accepted. The run may
        still be `queued` or `running` for a moment, so check its status afterwards."""
        response = self._http.request("POST", path_id(RUNS, run_id, "/cancel"))
        return Run.model_validate(response.body)

    def retry(self, run_id: str) -> Run:
        """Retry a failed run as a new run. The original is kept."""
        response = self._http.request("POST", path_id(RUNS, run_id, "/retry"))
        return Run.model_validate(response.body)
