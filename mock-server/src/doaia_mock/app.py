"""A thin FastAPI layer over MockApi. It hands every request to the mock and returns its answer."""

from __future__ import annotations

from fastapi import FastAPI, Request, Response

from .api import MockApi
from .http import HttpRequest

METHODS = ["GET", "POST", "PATCH", "PUT", "DELETE"]


def create_app(api: MockApi | None = None) -> FastAPI:
    mock = api or MockApi()
    app = FastAPI(title="DOAIA mock server", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.mock = mock

    @app.api_route("/{full_path:path}", methods=METHODS, include_in_schema=False)
    async def dispatch(request: Request, full_path: str) -> Response:
        query: dict[str, str] = {}
        for key, value in request.query_params.multi_items():
            query.setdefault(key, value)
        result = mock.handle(
            HttpRequest(
                method=request.method,
                path=request.url.path,
                query=query,
                headers={key.lower(): value for key, value in request.headers.items()},
                body=await request.body(),
            )
        )
        if result.body is None:
            return Response(status_code=result.status, headers=result.headers)
        return Response(
            content=result.body_bytes(),
            status_code=result.status,
            headers=result.headers,
            media_type="application/json",
        )

    return app
