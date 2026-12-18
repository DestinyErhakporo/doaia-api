"""In-memory storage for workflows. Every version of a workflow is kept, because a run uses the
version it started with, even after the workflow is edited."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .clock import Clock, iso
from .http import JsonObject
from .ids import Sequence
from .seed import SEED_CREATED_AT, predefined_workflows

_FULL_KEYS = ("input_schema", "steps", "outputs")


@dataclass
class WorkflowVersion:
    version: int
    name: str
    description: str
    input_schema: JsonObject
    steps: list[Any]
    outputs: JsonObject


@dataclass
class WorkflowRecord:
    id: str
    type: str
    status: str
    created_at: str
    updated_at: str
    seq: int
    versions: list[WorkflowVersion] = field(default_factory=list)

    @property
    def latest(self) -> WorkflowVersion:
        return self.versions[-1]

    def definition(self) -> JsonObject:
        current = self.latest
        return copy.deepcopy(
            {
                "name": current.name,
                "description": current.description,
                "input_schema": current.input_schema,
                "steps": current.steps,
                "outputs": current.outputs,
            }
        )

    def summary(self) -> JsonObject:
        current = self.latest
        return {
            "id": self.id,
            "name": current.name,
            "description": current.description,
            "type": self.type,
            "status": self.status,
            "version": current.version,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def full(self) -> JsonObject:
        return {**self.summary(), **{k: v for k, v in self.definition().items() if k in _FULL_KEYS}}

    def at_version(self, number: int) -> WorkflowVersion | None:
        for item in self.versions:
            if item.version == number:
                return item
        return None


class WorkflowStore:
    def __init__(self, clock: Clock, ids: Sequence) -> None:
        self._clock = clock
        self._ids = ids
        self._records: dict[str, WorkflowRecord] = {}
        self._seq = 0
        for item in predefined_workflows():
            self._add(item["id"], "predefined", item, SEED_CREATED_AT)

    def _add(
        self, workflow_id: str, kind: str, definition: JsonObject, created_at: str
    ) -> WorkflowRecord:
        self._seq += 1
        record = WorkflowRecord(
            id=workflow_id,
            type=kind,
            status="active",
            created_at=created_at,
            updated_at=created_at,
            seq=self._seq,
            versions=[
                WorkflowVersion(
                    version=1,
                    name=definition["name"],
                    description=definition["description"],
                    input_schema=copy.deepcopy(definition["input_schema"]),
                    steps=copy.deepcopy(definition["steps"]),
                    outputs=copy.deepcopy(definition["outputs"]),
                )
            ],
        )
        self._records[workflow_id] = record
        return record

    def create(self, definition: JsonObject) -> WorkflowRecord:
        stamp = iso(self._clock.now())
        return self._add(self._ids.next("wf"), "custom", definition, stamp)

    def get(self, workflow_id: str) -> WorkflowRecord | None:
        return self._records.get(workflow_id)

    def update(self, record: WorkflowRecord, definition: JsonObject) -> None:
        record.versions.append(
            WorkflowVersion(
                version=record.latest.version + 1,
                name=definition["name"],
                description=definition["description"],
                input_schema=copy.deepcopy(definition["input_schema"]),
                steps=copy.deepcopy(definition["steps"]),
                outputs=copy.deepcopy(definition["outputs"]),
            )
        )
        record.updated_at = iso(self._clock.now())

    def archive(self, record: WorkflowRecord) -> None:
        record.status = "archived"
        record.updated_at = iso(self._clock.now())

    def find_all(self, kind: str | None, status: str) -> list[WorkflowRecord]:
        found = [
            r
            for r in self._records.values()
            if (kind is None or r.type == kind) and (status == "all" or r.status == status)
        ]
        return sorted(found, key=lambda r: r.seq, reverse=True)
