"""A few checks through the real FastAPI layer. The rules themselves are tested without it."""

from fastapi.testclient import TestClient

from doaia_mock.app import create_app

from .helpers import make_api, onboarding

AUTH = {"Authorization": "Bearer local_test_key"}


def client() -> TestClient:
    return TestClient(create_app(make_api()))


def test_list_over_http() -> None:
    response = client().get("/v1/workflows", headers=AUTH)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert len(response.json()["data"]) == 3


def test_missing_token_over_http() -> None:
    response = client().get("/v1/workflows")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_create_get_and_archive_over_http() -> None:
    http = client()
    created = http.post("/v1/workflows", json=onboarding(), headers=AUTH)
    assert created.status_code == 201
    path = f"/v1/workflows/{created.json()['id']}"
    assert http.get(path, headers=AUTH).json()["version"] == 1
    gone = http.delete(path, headers=AUTH)
    assert gone.status_code == 204 and gone.content == b""


def test_query_parameters_reach_the_mock() -> None:
    response = client().get("/v1/workflows?limit=1", headers=AUTH)
    assert response.json()["pagination"]["has_more"] is True


def test_unknown_path_uses_the_error_envelope() -> None:
    response = client().get("/nothing", headers=AUTH)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_the_framework_docs_are_switched_off() -> None:
    assert client().get("/docs", headers=AUTH).json()["error"]["code"] == "RESOURCE_NOT_FOUND"
