"""A fake server and a fake clock, so the client can be tested without a network or real waiting."""

import json
from typing import Any

import httpx

from doaia import DoaiaClient

BASE = "http://mock.test"


class Server:
    """Hands out canned answers in order and remembers every request it received."""

    def __init__(self, *answers: httpx.Response | Exception) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]

    def sent(self) -> Any:
        return json.loads(self.last.content)


class FakeTime:
    """Time that only moves when something sleeps. `sleeps` records every wait."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def monotonic(self) -> float:
        return self.now


def reply(status: int, body: Any = None, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status, json=body, headers=headers)


def client_for(server: Server, **options: Any) -> DoaiaClient:
    """A client wired to the fake server. Retries are off unless a test asks for them."""
    options.setdefault("max_retries", 0)
    return DoaiaClient("test-key", base_url=BASE, transport=httpx.MockTransport(server), **options)


def timed_client(server: Server, clock: FakeTime, **options: Any) -> DoaiaClient:
    """A client with retries on and a fake clock, so nothing really waits."""
    options.setdefault("max_retries", 2)
    return client_for(server, sleep=clock.sleep, monotonic=clock.monotonic, **options)
