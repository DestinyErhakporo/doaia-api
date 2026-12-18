"""The JSON Schema subset the mock understands.

Workflow input schemas may use only the keywords listed in SUPPORTED_KEYWORDS. A schema with any
other keyword is rejected, so nothing is ever ignored silently. The same subset is used to check
run input against a workflow's schema.
"""

from __future__ import annotations

from typing import Any

from .errors import detail
from .http import Detail

SUPPORTED_KEYWORDS = (
    "type",
    "properties",
    "required",
    "enum",
    "minLength",
    "maxLength",
    "minimum",
    "maximum",
)
SUPPORTED_TYPES = ("object", "string", "number", "integer", "boolean")


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def check_schema(schema: Any, path: str, *, root: bool = False) -> list[Detail]:
    """Return a detail for every problem in a schema definition."""
    if not isinstance(schema, dict):
        return [detail(path, "Must be an object.")]
    found: list[Detail] = []
    if root and schema.get("type") != "object":
        found.append(detail(f"{path}.type", "The top-level type must be 'object'."))
    for key, value in schema.items():
        where = f"{path}.{key}"
        if key not in SUPPORTED_KEYWORDS:
            allowed = ", ".join(SUPPORTED_KEYWORDS)
            found.append(
                detail(where, f"Unsupported keyword '{key}'. Supported keywords: {allowed}.")
            )
        elif key == "type":
            if value not in SUPPORTED_TYPES:
                allowed = ", ".join(SUPPORTED_TYPES)
                found.append(detail(where, f"Must be one of: {allowed}."))
        elif key == "properties":
            if not isinstance(value, dict):
                found.append(detail(where, "Must be an object."))
            else:
                for name, sub in value.items():
                    found += check_schema(sub, f"{where}.{name}")
        elif key == "required":
            if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                found.append(detail(where, "Must be a list of strings."))
        elif key == "enum":
            if not isinstance(value, list) or not value:
                found.append(detail(where, "Must be a non-empty list."))
        elif key in ("minLength", "maxLength"):
            if not _is_int(value) or value < 0:
                found.append(detail(where, "Must be a whole number of 0 or more."))
        elif key in ("minimum", "maximum") and not _is_number(value):
            found.append(detail(where, "Must be a number."))
    return found


def _type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return _is_int(value) or (isinstance(value, float) and value.is_integer())
    if expected == "number":
        return _is_number(value)
    return False


def _same(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


def validate_instance(value: Any, schema: dict[str, Any], path: str) -> list[Detail]:
    """Check a value against a schema that already passed check_schema."""
    expected = schema.get("type")
    if isinstance(expected, str) and not _type_matches(value, expected):
        return [detail(path, f"Must be of type {expected}.")]
    found: list[Detail] = []
    if "enum" in schema and not any(_same(value, option) for option in schema["enum"]):
        found.append(detail(path, "Must be one of the allowed values."))
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            found.append(detail(path, f"Must be at least {schema['minLength']} characters."))
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            found.append(detail(path, f"Must be at most {schema['maxLength']} characters."))
    if _is_number(value):
        if "minimum" in schema and value < schema["minimum"]:
            found.append(detail(path, f"Must be at least {schema['minimum']}."))
        if "maximum" in schema and value > schema["maximum"]:
            found.append(detail(path, f"Must be at most {schema['maximum']}."))
    if isinstance(value, dict):
        for name in schema.get("required", []):
            if name not in value:
                found.append(detail(f"{path}.{name}", "This field is required."))
        for name, sub in schema.get("properties", {}).items():
            if name in value:
                found += validate_instance(value[name], sub, f"{path}.{name}")
    return found
