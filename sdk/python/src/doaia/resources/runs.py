"""Run operations."""

from __future__ import annotations

import uuid
from collections.abc import Iterator, Mapping, Sequence
from datetime import datetime
from typing import Any

from .._http import HttpTransport
from ..errors import RunWaitTimeoutError
from ..models.common import Pagination
from ..models.runs import (
    ExecutionMode,
    Run,
    RunCreateRequest,
    RunList,
    RunResult,
    RunStatus,
    RunWithResult,
)
from ._util import paginate, path_id, query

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

        Every call carries an idempotency key, so a retry after a network failure can't start a
        second run. Pass your own `idempotency_key` to control it, for example to make a repeat of
        the same call later on safe too. Otherwise the SDK makes one up for each call and reuses it
        across that call's retries.
        """
        payload: dict[str, Any] = {"input": dict(input)}
        if mode is not None:
            payload["execution_mode"] = mode
        if wait_timeout_seconds is not None:
            payload["wait_timeout_seconds"] = wait_timeout_seconds
        body = RunCreateRequest.model_validate(payload).to_json()
        headers = {"Idempotency-Key": idempotency_key or str(uuid.uuid4())}
        response = self._http.request(
            "POST",
            path_id("/v1/workflows", workflow_id, "/runs"),
            retry="safe",
            json=body,
            headers=headers,
        )
        if response.status == 200:
            return RunWithResult.model_validate(response.body)
        return Run.model_validate(response.body)

    def get(self, run_id: str) -> Run:
        response = self._http.request("GET", path_id(RUNS, run_id), retry="safe")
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
        response = self._http.request("GET", RUNS, retry="safe", params=params)
        return RunList.model_validate(response.body)

    def list_all(
        self,
        *,
        page_size: int | None = None,
        status: RunStatus | None = None,
        workflow_id: str | None = None,
        created_after: datetime | str | None = None,
        created_before: datetime | str | None = None,
    ) -> Iterator[Run]:
        """Every run, one at a time. The next page is requested only when it's needed."""

        def fetch(cursor: str | None) -> tuple[Sequence[Run], Pagination]:
            page = self.list(
                limit=page_size,
                cursor=cursor,
                status=status,
                workflow_id=workflow_id,
                created_after=created_after,
                created_before=created_before,
            )
            return page.data, page.pagination

        return paginate(fetch)

    def results(self, run_id: str) -> RunResult:
        """The final result of a run that succeeded. Raises `RunNotCompletedError` if it hasn't
        finished, and `InvalidStateError` if it failed or was cancelled."""
        response = self._http.request("GET", path_id(RUNS, run_id, "/results"), retry="safe")
        return RunResult.model_validate(response.body)

    def cancel(self, run_id: str) -> Run:
        """Ask for a run to be cancelled. The answer means the request was accepted. The run may
        still be `queued` or `running` for a moment, so check its status afterwards."""
        response = self._http.request("POST", path_id(RUNS, run_id, "/cancel"), retry="limited")
        return Run.model_validate(response.body)

    def retry(self, run_id: str) -> Run:
        """Retry a failed run as a new run. The original is kept."""
        response = self._http.request("POST", path_id(RUNS, run_id, "/retry"), retry="limited")
        return Run.model_validate(response.body)

    def wait(self, run_id: str, *, timeout: float = 60.0, poll_interval: float = 1.0) -> Run:
        """Check on a run until it reaches a final state, then return it.

        A run that failed or was cancelled is returned like any other, so look at its `status`
        and `failure`. If `timeout` seconds pass first, this raises `RunWaitTimeoutError`, which
        carries the last state it saw. Errors from the server are raised, never swallowed. A
        cancellation that was only requested doesn't count: the run isn't cancelled until its
        status says so.
        """
        if timeout <= 0 or poll_interval <= 0:
            raise ValueError("timeout and poll_interval must be greater than zero.")
        deadline = self._http.monotonic() + timeout
        while True:
            run = self.get(run_id)
            if run.is_finished:
                return run
            remaining = deadline - self._http.monotonic()
            if remaining <= 0:
                raise RunWaitTimeoutError(
                    f"Run {run_id} was still {run.status} after {timeout:g} seconds.",
                    run=run,
                    timeout=timeout,
                )
            self._http.sleep(min(poll_interval, remaining))

    def create_and_wait(
        self,
        workflow_id: str,
        *,
        input: Mapping[str, Any],
        timeout: float = 60.0,
        poll_interval: float = 1.0,
        idempotency_key: str | None = None,
    ) -> Run:
        """Start a run and wait for it to finish. This is `create` followed by `wait`, nothing more."""
        run = self.create(workflow_id, input=input, idempotency_key=idempotency_key)
        if run.is_finished:
            return run
        return self.wait(run.id, timeout=timeout, poll_interval=poll_interval)
