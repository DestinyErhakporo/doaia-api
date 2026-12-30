"""Workflow operations."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from datetime import datetime
from typing import Any, Literal

from .._http import HttpTransport
from ..models.common import Pagination
from ..models.runs import Run, RunList, RunStatus
from ..models.workflows import (
    Workflow,
    WorkflowCreateRequest,
    WorkflowList,
    WorkflowSummary,
    WorkflowType,
    WorkflowUpdateRequest,
)
from ._util import paginate, path_id, query

WORKFLOWS = "/v1/workflows"
WorkflowFilter = Literal["active", "archived", "all"]


class WorkflowsResource:
    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        type: WorkflowType | None = None,
        status: WorkflowFilter | None = None,
    ) -> WorkflowList:
        """One page of workflows, newest first. Archived ones are hidden unless you ask."""
        params = query(limit=limit, cursor=cursor, type=type, status=status)
        response = self._http.request("GET", WORKFLOWS, retry="safe", params=params)
        return WorkflowList.model_validate(response.body)

    def list_all(
        self,
        *,
        page_size: int | None = None,
        type: WorkflowType | None = None,
        status: WorkflowFilter | None = None,
    ) -> Iterator[WorkflowSummary]:
        """Every workflow, one at a time. The next page is requested only when it's needed."""

        def fetch(cursor: str | None) -> tuple[Sequence[WorkflowSummary], Pagination]:
            page = self.list(limit=page_size, cursor=cursor, type=type, status=status)
            return page.data, page.pagination

        return paginate(fetch)

    def create(
        self,
        *,
        name: str,
        steps: Sequence[Mapping[str, Any]],
        outputs: Mapping[str, Mapping[str, str]],
        description: str | None = None,
        input_schema: Mapping[str, Any] | None = None,
    ) -> Workflow:
        """Create a custom workflow. The request is checked here before anything is sent."""
        payload: dict[str, Any] = {"name": name, "steps": list(steps), "outputs": dict(outputs)}
        if description is not None:
            payload["description"] = description
        if input_schema is not None:
            payload["input_schema"] = dict(input_schema)
        body = WorkflowCreateRequest.model_validate(payload).to_json()
        response = self._http.request("POST", WORKFLOWS, retry="limited", json=body)
        return Workflow.model_validate(response.body)

    def get(self, workflow_id: str) -> Workflow:
        response = self._http.request("GET", path_id(WORKFLOWS, workflow_id), retry="safe")
        return Workflow.model_validate(response.body)

    def update(
        self,
        workflow_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        input_schema: Mapping[str, Any] | None = None,
        steps: Sequence[Mapping[str, Any]] | None = None,
        outputs: Mapping[str, Mapping[str, str]] | None = None,
    ) -> Workflow:
        """Change a custom workflow. Only the fields you pass are sent, and each one replaces
        the old value as a whole. A successful update raises the version by one."""
        payload: dict[str, Any] = {}
        if name is not None:
            payload["name"] = name
        if description is not None:
            payload["description"] = description
        if input_schema is not None:
            payload["input_schema"] = dict(input_schema)
        if steps is not None:
            payload["steps"] = list(steps)
        if outputs is not None:
            payload["outputs"] = dict(outputs)
        body = WorkflowUpdateRequest.model_validate(payload).to_json()
        response = self._http.request(
            "PATCH", path_id(WORKFLOWS, workflow_id), retry="limited", json=body
        )
        return Workflow.model_validate(response.body)

    def archive(self, workflow_id: str) -> None:
        """Archive a custom workflow. Its history stays, but it can't start new runs. Archiving
        twice is harmless, which is why this one is retried like a read."""
        self._http.request("DELETE", path_id(WORKFLOWS, workflow_id), retry="safe")

    def runs(
        self,
        workflow_id: str,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        status: RunStatus | None = None,
        created_after: datetime | str | None = None,
        created_before: datetime | str | None = None,
    ) -> RunList:
        """One page of this workflow's runs, newest first."""
        params = query(
            limit=limit,
            cursor=cursor,
            status=status,
            created_after=created_after,
            created_before=created_before,
        )
        response = self._http.request(
            "GET", path_id(WORKFLOWS, workflow_id, "/runs"), retry="safe", params=params
        )
        return RunList.model_validate(response.body)

    def runs_all(
        self,
        workflow_id: str,
        *,
        page_size: int | None = None,
        status: RunStatus | None = None,
        created_after: datetime | str | None = None,
        created_before: datetime | str | None = None,
    ) -> Iterator[Run]:
        """Every run of this workflow, one at a time."""

        def fetch(cursor: str | None) -> tuple[Sequence[Run], Pagination]:
            page = self.runs(
                workflow_id,
                limit=page_size,
                cursor=cursor,
                status=status,
                created_after=created_after,
                created_before=created_before,
            )
            return page.data, page.pagination

        return paginate(fetch)
