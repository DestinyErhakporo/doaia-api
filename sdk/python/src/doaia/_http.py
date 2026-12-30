"""One place that talks to the network.

It sends a request, retries when that is safe, turns network failures into the SDK's transport
errors, and turns error responses into API errors. Everything above this layer only sees a
successful answer.

Retrying is only safe when repeating the request can't create a duplicate. Two modes cover the
operations:

    "safe"     reads, archiving, and run creation (which always carries an idempotency key).
               Retried on 429, 500, 503 and on network failures.
    "limited"  creating or updating a workflow, cancelling, retrying a run. After a network failure
               or a 5xx we can't know whether the request was processed, so these are retried
               on 429 only, where the server says it didn't process the request.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from .errors import (
    APIError,
    DoaiaConnectionError,
    DoaiaTimeoutError,
    RateLimitError,
    ServerError,
    TransportError,
    error_from_response,
)

USER_AGENT = "doaia-python/0.1.0 (prototype)"
RetryMode = Literal["safe", "limited"]

BACKOFF_BASE = 0.5
BACKOFF_MAX = 8.0


@dataclass(frozen=True)
class Response:
    status: int
    body: Any
    headers: Mapping[str, str]


def _read_json(response: httpx.Response) -> Any:
    """The body as JSON, or None when there is no body or it isn't JSON."""
    if not response.content:
        return None
    try:
        return response.json()
    except ValueError:
        return None


class HttpTransport:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        timeout: float,
        transport: httpx.BaseTransport | None = None,
        max_retries: int = 2,
        max_retry_seconds: float = 30.0,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = httpx.Client(
            base_url=base_url,
            timeout=timeout,
            transport=transport,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        self._max_retries = max_retries
        self._max_retry_seconds = max_retry_seconds
        self.sleep = sleep
        self.monotonic = monotonic

    def request(
        self,
        method: str,
        path: str,
        *,
        retry: RetryMode,
        json: Any = None,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Response:
        started = self.monotonic()
        attempt = 0
        while True:
            try:
                return self._send(method, path, json, params, headers)
            except (APIError, TransportError) as error:
                delay = self._delay_before_retry(error, retry, attempt, started)
                if delay is None:
                    raise
                self.sleep(delay)
                attempt += 1

    def _send(
        self,
        method: str,
        path: str,
        json: Any,
        params: Mapping[str, str] | None,
        headers: Mapping[str, str] | None,
    ) -> Response:
        try:
            response = self._client.request(method, path, json=json, params=params, headers=headers)
        except httpx.TimeoutException as error:
            raise DoaiaTimeoutError(str(error) or "The request timed out.") from error
        except httpx.TransportError as error:
            raise DoaiaConnectionError(str(error) or "The server could not be reached.") from error
        body = _read_json(response)
        if not response.is_success:
            raise error_from_response(response.status_code, body, response.headers)
        if response.content and body is None:
            raise TransportError("The server's answer was not valid JSON.")
        return Response(response.status_code, body, response.headers)

    def _delay_before_retry(
        self, error: Exception, mode: RetryMode, attempt: int, started: float
    ) -> float | None:
        """Seconds to wait before trying again, or None if the error should be raised now."""
        if attempt >= self._max_retries:
            return None
        hint: float | None = None
        if isinstance(error, RateLimitError):
            hint = error.retry_after
        elif isinstance(error, ServerError):
            if mode != "safe" or error.status not in (500, 503):
                return None
        elif isinstance(error, TransportError):
            if mode != "safe":
                return None
        else:
            return None
        backoff = min(BACKOFF_MAX, BACKOFF_BASE * 2**attempt)
        delay = backoff * (0.5 + 0.5 * random.random())
        if hint is not None:
            delay = max(hint, 0.0)
        if self.monotonic() - started + delay > self._max_retry_seconds:
            return None
        return delay

    def close(self) -> None:
        self._client.close()
