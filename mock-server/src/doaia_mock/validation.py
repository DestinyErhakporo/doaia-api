"""Request shape checks and workflow definition checks.

Two kinds of problem get two status codes, as the contract describes:

* 400 INVALID_REQUEST: the request itself is wrong. The body isn't JSON, isn't an object, or has a
  missing, unknown or wrongly typed top-level field.
* 422 VALIDATION_ERROR: the request is well formed but its content fails validation. That covers
  the steps, outputs and input schema of a workflow, and the length limits on name and description.

The length limits on name and description are not spelled out in the contract yet, so they are
listed as an open question (C12) in the project notes.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .errors import detail, invalid_request
from .http import Detail, JsonObject
from .schema import check_schema

MAX_BODY_BYTES = 256 * 1024
MAX_STEPS = 20
MAX_OUTPUTS = 20

STEP_TYPES = ("ai.generate", "ai.summarize", "data.transform")
REQUIRED_INPUT = {"ai.generate": "prompt", "ai.summarize": "text", "data.transform": "value"}
OUTPUT_FIELD = {"ai.generate": "text", "ai.summarize": "summary", "data.transform": "value"}
ALLOWED_CONFIG = {
    "ai.generate": ("instruction",),
    "ai.summarize": ("max_words",),
    "data.transform": ("operation",),
}
TRANSFORMS = ("uppercase", "lowercase", "trim")

STEP_ID = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
OUTPUT_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
REFERENCE = re.compile(
    r"^(input\.[a-z][a-z0-9_]*|steps\.[a-z][a-z0-9_]*\.output\.[a-z][a-z0-9_]*)$"
)

TOP_LEVEL_TYPES: dict[str, tuple[type, str]] = {
    "name": (str, "a string"),
    "description": (str, "a string"),
    "input_schema": (dict, "an object"),
    "steps": (list, "an array"),
    "outputs": (dict, "an object"),
}

StepIndex = dict[str, tuple[int, str]]


def parse_body(raw: bytes) -> JsonObject:
    """Turn a request body into a JSON object, or raise a 400."""
    if not raw.strip():
        raise invalid_request("The request needs a JSON body.")
    try:
        data = json.loads(raw)
    except ValueError:
        raise invalid_request("The request body is not valid JSON.") from None
    if not isinstance(data, dict):
        raise invalid_request("The request body must be a JSON object.")
    return data


def _check_top_level(body: JsonObject, required: tuple[str, ...]) -> None:
    problems: list[Detail] = []
    for key in body:
        if key not in TOP_LEVEL_TYPES:
            problems.append(detail(key, "Unknown field."))
    for key in required:
        if key not in body:
            problems.append(detail(key, "This field is required."))
    for key, (expected, label) in TOP_LEVEL_TYPES.items():
        if key in body and not isinstance(body[key], expected):
            problems.append(detail(key, f"Must be {label}."))
    if problems:
        raise invalid_request("The request body is not valid.", problems)


def check_create_shape(body: JsonObject) -> None:
    _check_top_level(body, ("name", "steps", "outputs"))


def check_update_shape(body: JsonObject) -> None:
    if not body:
        raise invalid_request("Send at least one field to update.")
    _check_top_level(body, ())


def _input_fields(input_schema: Any) -> set[str]:
    if isinstance(input_schema, dict) and isinstance(input_schema.get("properties"), dict):
        return set(input_schema["properties"])
    return set()


def _step_index(steps: list[Any]) -> StepIndex:
    index: StepIndex = {}
    for position, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        step_id, step_type = step.get("id"), step.get("type")
        if isinstance(step_id, str) and step_id not in index:
            index[step_id] = (position, step_type if isinstance(step_type, str) else "")
    return index


def _check_reference(
    ref: str, path: str, position: int | None, input_fields: set[str], index: StepIndex
) -> list[Detail]:
    if not REFERENCE.match(ref):
        return [detail(path, "Use 'input.<field>' or 'steps.<step_id>.output.<field>'.")]
    parts = ref.split(".")
    if parts[0] == "input":
        if parts[1] not in input_fields:
            return [detail(path, f"The workflow input has no field '{parts[1]}'.")]
        return []
    step_id, output = parts[1], parts[3]
    if step_id not in index:
        return [detail(path, f"References unknown step '{step_id}'.")]
    where, step_type = index[step_id]
    if position is not None and where >= position:
        return [detail(path, "References an output of a step that is not declared earlier.")]
    expected = OUTPUT_FIELD.get(step_type)
    if expected is not None and output != expected:
        return [
            detail(path, f"The {step_type} step '{step_id}' has one output field, '{expected}'.")
        ]
    return []


def _check_value(
    value: Any, path: str, position: int | None, input_fields: set[str], index: StepIndex
) -> list[Detail]:
    if isinstance(value, str):
        return []
    if isinstance(value, dict):
        ref = value.get("ref")
        if set(value) != {"ref"} or not isinstance(ref, str):
            return [detail(path, "A reference is an object with exactly one field, 'ref'.")]
        return _check_reference(ref, path, position, input_fields, index)
    return [detail(path, "Must be a string or a reference object.")]


def _check_config(step: dict[str, Any], step_type: str, base: str) -> list[Detail]:
    if "config" not in step:
        if step_type == "data.transform":
            return [detail(f"{base}.config", "This field is required for data.transform.")]
        return []
    config = step["config"]
    if not isinstance(config, dict):
        return [detail(f"{base}.config", "Must be an object.")]
    found: list[Detail] = []
    for key in config:
        if key not in ALLOWED_CONFIG[step_type]:
            found.append(detail(f"{base}.config.{key}", f"Unknown field for {step_type}."))
    path = f"{base}.config"
    if step_type == "ai.generate" and "instruction" in config:
        text = config["instruction"]
        if not isinstance(text, str) or len(text) > 2000:
            found.append(
                detail(f"{path}.instruction", "Must be a string of at most 2000 characters.")
            )
    if step_type == "ai.summarize" and "max_words" in config:
        words = config["max_words"]
        if isinstance(words, bool) or not isinstance(words, int) or not 1 <= words <= 1000:
            found.append(detail(f"{path}.max_words", "Must be a whole number from 1 to 1000."))
    if step_type == "data.transform":
        if "operation" not in config:
            found.append(detail(f"{path}.operation", "This field is required."))
        elif config["operation"] not in TRANSFORMS:
            found.append(detail(f"{path}.operation", f"Must be one of: {', '.join(TRANSFORMS)}."))
    return found


def _check_step(
    step: Any, position: int, seen: set[str], input_fields: set[str], index: StepIndex
) -> list[Detail]:
    base = f"steps[{position}]"
    if not isinstance(step, dict):
        return [detail(base, "Must be an object.")]
    found: list[Detail] = []
    for key in step:
        if key not in ("id", "type", "input", "config"):
            found.append(detail(f"{base}.{key}", "Unknown field."))
    step_id = step.get("id")
    if not isinstance(step_id, str) or not STEP_ID.match(step_id):
        found.append(
            detail(
                f"{base}.id",
                "Must start with a lowercase letter and use only lowercase letters, digits "
                "and underscores, up to 64 characters.",
            )
        )
    elif step_id in seen:
        found.append(detail(f"{base}.id", f"The step ID '{step_id}' is already used."))
    else:
        seen.add(step_id)
    step_type = step.get("type")
    if step_type not in STEP_TYPES:
        found.append(detail(f"{base}.type", f"Must be one of: {', '.join(STEP_TYPES)}."))
        return found
    needed = REQUIRED_INPUT[step_type]
    step_input = step.get("input")
    if not isinstance(step_input, dict):
        found.append(detail(f"{base}.input", "Must be an object."))
    else:
        for key in step_input:
            if key != needed:
                found.append(
                    detail(
                        f"{base}.input.{key}",
                        f"Unknown field. A {step_type} step takes '{needed}'.",
                    )
                )
        if needed not in step_input:
            found.append(detail(f"{base}.input.{needed}", "This field is required."))
        else:
            path = f"{base}.input.{needed}"
            found += _check_value(step_input[needed], path, position, input_fields, index)
    found += _check_config(step, step_type, base)
    return found


def validate_definition(
    *, name: str, description: str, input_schema: Any, steps: list[Any], outputs: JsonObject
) -> list[Detail]:
    """Return a detail for every problem in a workflow definition. An empty list means valid."""
    found: list[Detail] = []
    if not 1 <= len(name) <= 120:
        found.append(detail("name", "Must be 1 to 120 characters."))
    if len(description) > 1000:
        found.append(detail("description", "Must be at most 1000 characters."))
    found += check_schema(input_schema, "input_schema", root=True)
    input_fields = _input_fields(input_schema)
    index = _step_index(steps)
    if not 1 <= len(steps) <= MAX_STEPS:
        found.append(detail("steps", f"Must contain 1 to {MAX_STEPS} steps."))
    seen: set[str] = set()
    for position, step in enumerate(steps):
        found += _check_step(step, position, seen, input_fields, index)
    if not 1 <= len(outputs) <= MAX_OUTPUTS:
        found.append(detail("outputs", f"Must contain 1 to {MAX_OUTPUTS} outputs."))
    for output_name, value in outputs.items():
        path = f"outputs.{output_name}"
        if not OUTPUT_NAME.match(output_name):
            found.append(
                detail(
                    path,
                    "Output names start with a lowercase letter and use lowercase letters, "
                    "digits and underscores.",
                )
            )
        if not isinstance(value, dict):
            found.append(detail(path, "Must be a reference object."))
        else:
            found += _check_value(value, path, None, input_fields, index)
    return found


RUN_FIELDS = ("execution_mode", "wait_timeout_seconds", "input")
EXECUTION_MODES = ("sync", "async")
DEFAULT_WAIT_SECONDS = 30


def check_run_shape(body: JsonObject) -> tuple[str, int | None, JsonObject]:
    """Check a request to start a run. Returns the mode, the wait, and the run input."""
    problems: list[Detail] = []
    for key in body:
        if key not in RUN_FIELDS:
            problems.append(detail(key, "Unknown field."))
    if "input" not in body:
        problems.append(detail("input", "This field is required."))
    elif not isinstance(body["input"], dict):
        problems.append(detail("input", "Must be an object."))
    mode = body.get("execution_mode", "async")
    if mode not in EXECUTION_MODES:
        problems.append(detail("execution_mode", "Must be sync or async."))
    wait = body.get("wait_timeout_seconds")
    if "wait_timeout_seconds" in body:
        if isinstance(wait, bool) or not isinstance(wait, int) or not 1 <= wait <= 30:
            problems.append(detail("wait_timeout_seconds", "Must be a whole number from 1 to 30."))
        elif mode != "sync":
            problems.append(
                detail("wait_timeout_seconds", "Valid only when execution_mode is sync.")
            )
    if problems:
        raise invalid_request("The request body is not valid.", problems)
    return str(mode), wait, body["input"]
