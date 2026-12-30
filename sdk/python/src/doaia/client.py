"""The client you create to talk to the API."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from types import TracebackType
from typing import Self

import httpx

from ._http import HttpTransport
from .resources import RunsResource, WorkflowsResource

DEFAULT_BASE_URL = "https://api.example.com"


class DoaiaClient:
    """Talks to a DOAIA server. In this prototype that means the local mock server.

    `base_url` defaults to the placeholder host from the docs, which does not exist. Point it at
    your local mock, for example `http://127.0.0.1:8000`, or set the `DOAIA_BASE_URL` variable.
    The API key comes from `api_key` or the `DOAIA_API_KEY` variable.

    Requests that are safe to repeat are retried up to `max_retries` times, waiting longer each
    time and honoring a `Retry-After` hint, and never for longer than `max_retry_seconds` in
    total. Requests that could create a duplicate are retried only when the server says it didn't
    process them. `sleep` and `monotonic` exist so tests can run without real waiting.

    One client per thread is the supported way to use it.
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str | None = None,
        timeout: float = 10.0,
        max_retries: int = 2,
        max_retry_seconds: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        key = api_key or os.environ.get("DOAIA_API_KEY")
        if not key:
            raise ValueError("Pass api_key, or set the DOAIA_API_KEY environment variable.")
        if max_retries < 0:
            raise ValueError("max_retries can't be negative.")
        url = base_url or os.environ.get("DOAIA_BASE_URL") or DEFAULT_BASE_URL
        self._http = HttpTransport(
            api_key=key,
            base_url=url.rstrip("/"),
            timeout=timeout,
            transport=transport,
            max_retries=max_retries,
            max_retry_seconds=max_retry_seconds,
            sleep=sleep,
            monotonic=monotonic,
        )
        self.workflows = WorkflowsResource(self._http)
        self.runs = RunsResource(self._http)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
