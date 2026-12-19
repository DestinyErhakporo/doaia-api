import json
from typing import Any

from doaia_mock.api import DEFAULT_TOKEN, MockApi
from doaia_mock.clock import FakeClock
from doaia_mock.http import HttpRequest, HttpResponse


def make_api(**options: Any) -> MockApi:
    options.setdefault("clock", FakeClock())
    return MockApi(**options)


def make_world(**options: Any) -> tuple[MockApi, FakeClock]:
    """An API and the fake clock it runs on, so a test can move time."""
    clock = FakeClock()
    return MockApi(clock=clock, **options), clock


def call(
    api: MockApi,
    method: str,
    path: str,
    body: Any = None,
    query: dict[str, str] | None = None,
    token: str | None = DEFAULT_TOKEN,
    headers: dict[str, str] | None = None,
) -> HttpResponse:
    sent = {"authorization": f"Bearer {token}"} if token is not None else {}
    sent.update({key.lower(): value for key, value in (headers or {}).items()})
    raw = (
        body
        if isinstance(body, bytes)
        else (json.dumps(body).encode() if body is not None else b"")
    )
    return api.handle(HttpRequest(method, path, query or {}, sent, raw))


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


def new_workflow(api: MockApi) -> str:
    """Create the onboarding workflow and return its ID."""
    return str(call(api, "POST", "/v1/workflows", onboarding()).body["id"])


def start(
    api: MockApi,
    workflow_id: str,
    headers: dict[str, str] | None = None,
    **fields_: Any,
) -> HttpResponse:
    body = {"input": {"customer_name": "Alex"}, **fields_}
    return call(api, "POST", f"/v1/workflows/{workflow_id}/runs", body, headers=headers)


def get_run(api: MockApi, run_id: str) -> dict[str, Any]:
    response = call(api, "GET", f"/v1/runs/{run_id}")
    assert response.status == 200, response.body
    return dict(response.body)


def scenario(text: str) -> dict[str, str]:
    return {"X-Mock-Scenario": text}
