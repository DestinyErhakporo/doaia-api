"""One place that talks to the network.

It sends a request, turns network failures into the SDK's transport errors, and turns error
responses into API errors. Everything above this layer only sees a successful answer.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import httpx

from .errors import (
    DoaiaConnectionError,
    DoaiaTimeoutError,
    TransportError,
    error_from_response,
)

USER_AGENT = "doaia-python/0.1.0 (prototype)"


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

    def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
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

    def close(self) -> None:
        self._client.close()
