import json
from typing import Any

from doaia_mock.api import DEFAULT_TOKEN, MockApi
from doaia_mock.clock import FakeClock
from doaia_mock.http import HttpRequest, HttpResponse


def make_api(**options: Any) -> MockApi:
    options.setdefault("clock", FakeClock())
    return MockApi(**options)


def call(
    api: MockApi,
    method: str,
    path: str,
    body: Any = None,
    query: dict[str, str] | None = None,
    token: str | None = DEFAULT_TOKEN,
) -> HttpResponse:
    headers = {"authorization": f"Bearer {token}"} if token is not None else {}
    raw = (
        body
        if isinstance(body, bytes)
        else (json.dumps(body).encode() if body is not None else b"")
    )
    return api.handle(HttpRequest(method, path, query or {}, headers, raw))


def error_code(response: HttpResponse) -> str:
    return str(response.body["error"]["code"])


def fields(response: HttpResponse) -> list[str]:
    return [item["field"] for item in response.body["error"]["details"]]


def onboarding() -> dict[str, Any]:
    return {
        "name": "Customer onboarding",
        "description": "Drafts a short welcome message for a new customer.",
        "input_schema": {
            "type": "object",
            "properties": {"customer_name": {"type": "string"}},
            "required": ["customer_name"],
        },
        "steps": [
            {
                "id": "generate_welcome",
                "type": "ai.generate",
                "input": {"prompt": {"ref": "input.customer_name"}},
                "config": {"instruction": "Write a two-sentence welcome message."},
            },
            {
                "id": "tidy_welcome",
                "type": "data.transform",
                "input": {"value": {"ref": "steps.generate_welcome.output.text"}},
                "config": {"operation": "trim"},
            },
        ],
        "outputs": {"welcome_message": {"ref": "steps.tidy_welcome.output.value"}},
    }
