"""Reads examples out of the OpenAPI file, so the SDK is tested against the contract itself."""

from pathlib import Path
from typing import Any

import yaml

SPEC_PATH = Path(__file__).resolve().parents[4] / "openapi" / "openapi.yaml"
SPEC: dict[str, Any] = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))


def example(name: str) -> Any:
    return SPEC["components"]["examples"][name]["value"]


def error_example(response_name: str) -> Any:
    response = SPEC["components"]["responses"][response_name]
    return response["content"]["application/json"]["example"]
