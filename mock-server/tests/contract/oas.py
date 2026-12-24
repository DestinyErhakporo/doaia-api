"""Helpers for checking the mock against the OpenAPI file in the repo.

The OpenAPI file is loaded once, registered as a JSON Schema resource, and every response body is
validated with the real `jsonschema` library (draft 2020-12, which is what OpenAPI 3.1 uses). The
schemas point at each other with `$ref`, so they are validated through the registered document and
never handed to the validator on their own.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from doaia_mock.http import HttpResponse

SPEC_PATH = Path(__file__).resolve().parents[3] / "openapi" / "openapi.yaml"
OPENAPI_URI = "urn:doaia:openapi"

# These headers only appear in some situations, so a response doesn't have to carry them.
CONDITIONAL_HEADERS = {"Idempotent-Replayed"}

SPEC: dict[str, Any] = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
_REGISTRY = Registry().with_resource(
    OPENAPI_URI, Resource.from_contents(SPEC, default_specification=DRAFT202012)
)


def _format_checker() -> FormatChecker:
    checker = FormatChecker()

    @checker.checks("date-time", raises=ValueError)
    def is_date_time(value: object) -> bool:
        if isinstance(value, str):
            if "T" not in value:
                raise ValueError(value)
            datetime.fromisoformat(value)
        return True

    return checker


FORMAT_CHECKER = _format_checker()


def operations() -> dict[str, tuple[str, str, dict[str, Any]]]:
    """Every operation in the file: operation ID to (method, path, definition)."""
    found: dict[str, tuple[str, str, dict[str, Any]]] = {}
    for path, item in SPEC["paths"].items():
        for method, operation in item.items():
            found[operation["operationId"]] = (method.upper(), path, operation)
    return found


def documented_pairs() -> list[tuple[str, int]]:
    """Every (operation ID, status code) the contract documents."""
    return sorted(
        (op_id, int(code)) for op_id, (_, _, op) in operations().items() for code in op["responses"]
    )


def _resolve(node: dict[str, Any]) -> dict[str, Any]:
    ref = node.get("$ref")
    if ref is None:
        return node
    found: Any = SPEC
    for part in ref.removeprefix("#/").split("/"):
        found = found[part.replace("~1", "/").replace("~0", "~")]
    return dict(found)


def documented_response(op_id: str, status: int) -> dict[str, Any]:
    operation = operations()[op_id][2]
    return _resolve(operation["responses"][str(status)])


def body_problems(schema_ref: str, body: Any) -> list[str]:
    """Check a body against a component schema such as '#/components/schemas/Run'."""
    validator = Draft202012Validator(
        {"$ref": f"{OPENAPI_URI}{schema_ref}"}, registry=_REGISTRY, format_checker=FORMAT_CHECKER
    )
    problems = []
    for error in validator.iter_errors(body):
        where = "/".join(str(part) for part in error.absolute_path) or "(whole body)"
        problems.append(f"{where}: {error.message}")
    return problems


def check_response(op_id: str, response: HttpResponse) -> None:
    """Fail unless the response is one the contract documents for this operation."""
    method, path, operation = operations()[op_id]
    label = f"{op_id} ({method} {path}) answered {response.status}"
    documented = sorted(operation["responses"])
    assert str(response.status) in documented, (
        f"{label}, which the contract doesn't document ({documented})"
    )
    spec = documented_response(op_id, response.status)
    content = spec.get("content", {}).get("application/json")
    if content is None:
        assert response.body is None, f"{label} with a body, but the contract documents none"
    else:
        assert response.body is not None, f"{label} with no body, but the contract documents one"
        on_the_wire = json.loads(response.body_bytes())
        problems = body_problems(content["schema"]["$ref"], on_the_wire)
        assert not problems, f"{label} with a body that breaks the contract: {problems}"
    sent = {name.lower() for name in response.headers}
    for name in spec.get("headers", {}):
        if name not in CONDITIONAL_HEADERS:
            assert name.lower() in sent, f"{label} without the documented header {name}"
