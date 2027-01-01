"""Helpers for writing workflow steps.

They build plain dictionaries that match the contract, so you can also write steps by hand.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .models.workflows import REFERENCE_PATTERN

Value = str | Mapping[str, str]

_REFERENCE = re.compile(REFERENCE_PATTERN)


def ref(path: str) -> dict[str, str]:
    """Point at the run input (`input.field`) or an earlier step (`steps.step_id.output.field`)."""
    if not _REFERENCE.fullmatch(path):
        raise ValueError(
            f"{path!r} is not a valid reference. Use 'input.<field>' or 'steps.<step_id>.output.<field>'."
        )
    return {"ref": path}


def ai_generate(step_id: str, *, prompt: Value, instruction: str | None = None) -> dict[str, Any]:
    """Generate text from a prompt.

    `prompt` is a string or a `ref()`. Add an `instruction` to say how the text should be written.
    The step's output field is `text`.
    """
    step: dict[str, Any] = {"id": step_id, "type": "ai.generate", "input": {"prompt": prompt}}
    if instruction is not None:
        step["config"] = {"instruction": instruction}
    return step


def ai_summarize(step_id: str, *, text: Value, max_words: int | None = None) -> dict[str, Any]:
    """Summarize a piece of text.

    `text` is a string or a `ref()`. `max_words` sets the length limit, from 1 to 1000. Leave it
    out to use the server's default. The step's output field is `summary`.
    """
    step: dict[str, Any] = {"id": step_id, "type": "ai.summarize", "input": {"text": text}}
    if max_words is not None:
        step["config"] = {"max_words": max_words}
    return step


def data_transform(step_id: str, *, value: Value, operation: str) -> dict[str, Any]:
    """Change a string without calling a model.

    `operation` is `uppercase`, `lowercase` or `trim`. `value` is a string or a `ref()`. The
    step's output field is `value`.
    """
    return {
        "id": step_id,
        "type": "data.transform",
        "input": {"value": value},
        "config": {"operation": operation},
    }
