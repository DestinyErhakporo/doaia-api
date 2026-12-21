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


def test_idempotency_key_and_replay_header_over_http() -> None:
    http = client()
    workflow = http.post("/v1/workflows", json=onboarding(), headers=AUTH).json()["id"]
    sent = {**AUTH, "Idempotency-Key": "http-001"}
    body = {"input": {"customer_name": "Alex"}}
    first = http.post(f"/v1/workflows/{workflow}/runs", json=body, headers=sent)
    second = http.post(f"/v1/workflows/{workflow}/runs", json=body, headers=sent)
    assert first.status_code == second.status_code == 202
    assert second.json() == first.json()
    assert second.headers["idempotent-replayed"] == "true"
    assert "idempotent-replayed" not in first.headers


def test_sync_run_and_results_over_http() -> None:
    http = client()
    workflow = http.post("/v1/workflows", json=onboarding(), headers=AUTH).json()["id"]
    body = {"execution_mode": "sync", "input": {"customer_name": "Alex"}}
    run = http.post(f"/v1/workflows/{workflow}/runs", json=body, headers=AUTH)
    assert run.status_code == 200 and run.json()["status"] == "succeeded"
    results = http.get(f"/v1/runs/{run.json()['id']}/results", headers=AUTH)
    assert results.status_code == 200 and "welcome_message" in results.json()["result"]
    listing = http.get("/v1/runs", headers=AUTH).json()
    assert [item["id"] for item in listing["data"]] == [run.json()["id"]]


def test_cancel_and_unknown_run_over_http() -> None:
    http = client()
    workflow = http.post("/v1/workflows", json=onboarding(), headers=AUTH).json()["id"]
    body = {"input": {"customer_name": "Alex"}}
    run = http.post(f"/v1/workflows/{workflow}/runs", json=body, headers=AUTH).json()
    assert http.post(f"/v1/runs/{run['id']}/cancel", headers=AUTH).status_code == 202
    assert http.get("/v1/runs/run_missing", headers=AUTH).status_code == 404


def test_scenario_header_reaches_the_mock_when_controls_are_on() -> None:
    http = TestClient(create_app(make_api(enable_test_controls=True)))
    workflow = http.post("/v1/workflows", json=onboarding(), headers=AUTH).json()["id"]
    body = {"execution_mode": "sync", "input": {"customer_name": "Alex"}}
    sent = {**AUTH, "X-Mock-Scenario": "fail-step=generate_welcome"}
    run = http.post(f"/v1/workflows/{workflow}/runs", json=body, headers=sent)
    assert run.status_code == 200 and run.json()["failure"]["step_id"] == "generate_welcome"


def test_rate_limit_headers_survive_the_http_layer() -> None:
    api = make_api()
    api.arm_failures("rate-limit", 1)
    response = TestClient(create_app(api)).get("/v1/workflows", headers=AUTH)
    assert response.status_code == 429
    assert response.headers["retry-after"] == "1" and "x-ratelimit-limit" in response.headers
