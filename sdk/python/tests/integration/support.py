"""Wiring for tests that run the SDK against the mock server's real code, without a network.

The SDK talks HTTP to a transport. Here the transport hands each request straight to MockApi and
turns its answer back into an HTTP response. The SDK and the mock both run unchanged. The mock
runs on a fake clock, and the SDK's sleeps move that same clock, so waiting for a run to finish
takes no real time.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
from doaia_mock.api import DEFAULT_TOKEN, MockApi
from doaia_mock.clock import FakeClock
from doaia_mock.http import HttpRequest

from doaia import DoaiaClient, Workflow, ai_generate, data_transform, ref

BASE = "http://mock.test"
INPUT = {"customer_name": "Alex"}
TEXT = "[mock] Write a two-sentence welcome message. Alex"


class SharedTime:
    """The SDK's clock and the mock's clock, moving together whenever the SDK sleeps."""

    def __init__(self, mock_clock: FakeClock) -> None:
        self.mock_clock = mock_clock
        self.now = 0.0
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds
        self.mock_clock.advance(seconds)

    def monotonic(self) -> float:
        return self.now


class InProcessTransport(httpx.BaseTransport):
    """Sends requests to MockApi directly.

    `headers` are added to every request, which is how a test sets the mock's scenario header.
    `lose_responses` makes the first few responses vanish after the mock has processed the request,
    like a connection dropping on the way back.
    """

    def __init__(
        self, api: MockApi, *, headers: dict[str, str] | None = None, lose_responses: int = 0
    ) -> None:
        self.api = api
        self.extra_headers = {name.lower(): value for name, value in (headers or {}).items()}
        self.lose_responses = lose_responses
        self.requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        query: dict[str, str] = {}
        for key, value in request.url.params.multi_items():
            query.setdefault(key, value)
        headers = {name.lower(): value for name, value in request.headers.items()}
        headers.update(self.extra_headers)
        result = self.api.handle(
            HttpRequest(request.method, request.url.path, query, headers, request.read())
        )
        if self.lose_responses > 0:
            self.lose_responses -= 1
            raise httpx.ReadTimeout("The response was lost on the way back.", request=request)
        sent = dict(result.headers)
        body = result.body_bytes()
        if body:
            sent["Content-Type"] = "application/json"
        return httpx.Response(result.status, headers=sent, content=body)

    def posts(self) -> list[httpx.Request]:
        return [request for request in self.requests if request.method == "POST"]


def connect(
    api: MockApi,
    shared: SharedTime,
    *,
    headers: dict[str, str] | None = None,
    lose_responses: int = 0,
    api_key: str = DEFAULT_TOKEN,
    **options: Any,
) -> tuple[DoaiaClient, InProcessTransport]:
    transport = InProcessTransport(api, headers=headers, lose_responses=lose_responses)
    client = DoaiaClient(
        api_key,
        base_url=BASE,
        transport=transport,
        sleep=shared.sleep,
        monotonic=shared.monotonic,
        **options,
    )
    return client, transport


@dataclass
class World:
    """A mock server, its clock, and a client connected to it."""

    api: MockApi
    clock: FakeClock
    time: SharedTime
    client: DoaiaClient
    transport: InProcessTransport

    def connect(self, **options: Any) -> tuple[DoaiaClient, InProcessTransport]:
        """Another client on the same server, for example with a scenario header or flaky network."""
        return connect(self.api, self.time, **options)


def make_world(**options: Any) -> World:
    clock = FakeClock()
    api = MockApi(clock=clock, enable_test_controls=True)
    shared = SharedTime(clock)
    client, transport = connect(api, shared, **options)
    return World(api, clock, shared, client, transport)


def scenario(text: str) -> dict[str, str]:
    return {"X-Mock-Scenario": text}


def create_onboarding(client: DoaiaClient, name: str = "Customer onboarding") -> Workflow:
    return client.workflows.create(
        name=name,
        description="Drafts a short welcome message for a new customer.",
        input_schema={
            "type": "object",
            "properties": {"customer_name": {"type": "string"}},
            "required": ["customer_name"],
        },
        steps=[
            ai_generate(
                "generate_welcome",
                prompt=ref("input.customer_name"),
                instruction="Write a two-sentence welcome message.",
            ),
            data_transform(
                "tidy_welcome", value=ref("steps.generate_welcome.output.text"), operation="trim"
            ),
        ],
        outputs={"welcome_message": ref("steps.tidy_welcome.output.value")},
    )
