"""Workflow models, following the schemas in openapi/openapi.yaml."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator

from .common import Pagination, RequestModel, ResponseModel, Timestamp

WorkflowType = Literal["predefined", "custom"]
WorkflowStatus = Literal["active", "archived"]
Operation = Literal["uppercase", "lowercase", "trim"]

REFERENCE_PATTERN = r"^(input\.[a-z][a-z0-9_]*|steps\.[a-z][a-z0-9_]*\.output\.[a-z][a-z0-9_]*)$"
STEP_ID_PATTERN = r"^[a-z][a-z0-9_]{0,63}$"


class _Part(BaseModel):
    """Base for the parts of a workflow definition. The contract allows no extra fields in them."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Reference(_Part):
    """Reads a value from the run input or from an earlier step's output."""

    ref: StrictStr = Field(pattern=REFERENCE_PATTERN)


Value = StrictStr | Reference


class AiGenerateInput(_Part):
    prompt: Value


class AiGenerateConfig(_Part):
    instruction: StrictStr | None = Field(default=None, max_length=2000)


class AiGenerateStep(_Part):
    id: StrictStr = Field(pattern=STEP_ID_PATTERN)
    type: Literal["ai.generate"]
    input: AiGenerateInput
    config: AiGenerateConfig | None = None


class AiSummarizeInput(_Part):
    text: Value


class AiSummarizeConfig(_Part):
    max_words: StrictInt | None = Field(default=None, ge=1, le=1000)


class AiSummarizeStep(_Part):
    id: StrictStr = Field(pattern=STEP_ID_PATTERN)
    type: Literal["ai.summarize"]
    input: AiSummarizeInput
    config: AiSummarizeConfig | None = None


class DataTransformInput(_Part):
    value: Value


class DataTransformConfig(_Part):
    operation: Operation


class DataTransformStep(_Part):
    id: StrictStr = Field(pattern=STEP_ID_PATTERN)
    type: Literal["data.transform"]
    input: DataTransformInput
    config: DataTransformConfig


Step = Annotated[AiGenerateStep | AiSummarizeStep | DataTransformStep, Field(discriminator="type")]


# ---- what the API sends back


class WorkflowSummary(ResponseModel):
    id: StrictStr
    name: StrictStr
    description: StrictStr
    type: WorkflowType
    status: WorkflowStatus
    version: StrictInt
    created_at: Timestamp
    updated_at: Timestamp


class Workflow(WorkflowSummary):
    input_schema: dict[str, Any]
    steps: list[Step]
    outputs: dict[str, Reference]


class WorkflowList(ResponseModel):
    data: list[WorkflowSummary]
    pagination: Pagination


# ---- what the SDK sends


class WorkflowCreateRequest(RequestModel):
    name: StrictStr = Field(min_length=1, max_length=120)
    description: StrictStr | None = Field(default=None, max_length=1000)
    input_schema: dict[str, Any] | None = None
    steps: list[Step] = Field(min_length=1, max_length=20)
    outputs: dict[str, Reference] = Field(min_length=1, max_length=20)


class WorkflowUpdateRequest(RequestModel):
    name: StrictStr | None = Field(default=None, min_length=1, max_length=120)
    description: StrictStr | None = Field(default=None, max_length=1000)
    input_schema: dict[str, Any] | None = None
    steps: list[Step] | None = Field(default=None, min_length=1, max_length=20)
    outputs: dict[str, Reference] | None = Field(default=None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def at_least_one_field(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Send at least one field to update.")
        return self
