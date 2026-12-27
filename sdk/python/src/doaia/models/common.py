"""Pieces shared by every model."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr

# Timestamps arrive as ISO 8601 text, so this one field type is allowed to convert text to a datetime.
Timestamp = Annotated[datetime, Field(strict=False)]


class ResponseModel(BaseModel):
    """Base for things the API sends back.

    Fields the contract defines are checked, and a wrong type is an error. Fields the contract
    doesn't define are kept in `model_extra`, so a newer server doesn't break an older client.
    """

    model_config = ConfigDict(extra="allow", frozen=True)


class RequestModel(BaseModel):
    """Base for things the SDK sends. Unknown fields are refused, as the contract refuses them."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    def to_json(self) -> dict[str, object]:
        """The JSON body to send. Fields you never set are left out."""
        return self.model_dump(mode="json", exclude_unset=True)


class Pagination(ResponseModel):
    limit: StrictInt
    next_cursor: StrictStr | None
    has_more: StrictBool


class ErrorDetail(ResponseModel):
    field: StrictStr
    message: StrictStr
