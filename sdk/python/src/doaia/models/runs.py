"""Run models, following the schemas in openapi/openapi.yaml."""

from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import Field, StrictInt, StrictStr, model_validator

from .common import Pagination, RequestModel, ResponseModel, Timestamp

RunStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]
ExecutionMode = Literal["sync", "async"]
FailureCode = Literal["STEP_FAILED", "EXECUTION_TIMEOUT", "INTERNAL_ERROR"]


class RunFailure(ResponseModel):
    code: FailureCode
    message: StrictStr
    step_id: StrictStr | None


class Run(ResponseModel):
    id: StrictStr
    workflow_id: StrictStr
    workflow_version: StrictInt
    status: RunStatus
    execution_mode: ExecutionMode
    attempt: StrictInt
    original_run_id: StrictStr | None
    created_at: Timestamp
    started_at: Timestamp | None
    completed_at: Timestamp | None
    cancel_requested_at: Timestamp | None
    failure: RunFailure | None

    @property
    def is_finished(self) -> bool:
        return self.status in ("succeeded", "failed", "cancelled")


class RunWithResult(Run):
    """What a synchronous run returns when it finishes inside the wait."""

    result: dict[str, Any] | None


class RunResult(ResponseModel):
    run_id: StrictStr
    status: Literal["succeeded"]
    result: dict[str, Any]
    step_outputs: dict[str, dict[str, Any]]
    completed_at: Timestamp


class RunList(ResponseModel):
    data: list[Run]
    pagination: Pagination


class RunCreateRequest(RequestModel):
    execution_mode: ExecutionMode | None = None
    wait_timeout_seconds: StrictInt | None = Field(default=None, ge=1, le=30)
    input: dict[str, Any]

    @model_validator(mode="after")
    def wait_needs_sync(self) -> Self:
        if self.wait_timeout_seconds is not None and self.execution_mode != "sync":
            raise ValueError("wait_timeout_seconds is valid only when execution_mode is sync.")
        return self
