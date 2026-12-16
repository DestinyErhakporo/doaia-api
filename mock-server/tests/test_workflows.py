import copy
from typing import Any

from doaia_mock.api import MockApi
from doaia_mock.http import HttpResponse

from .helpers import call, error_code, fields, make_api, onboarding


def create(api: MockApi, body: dict[str, Any] | None = None) -> HttpResponse:
    return call(api, "POST", "/v1/workflows", body or onboarding())


# ---- authentication


def test_missing_and_wrong_tokens_get_401() -> None:
    api = make_api()
    for token in (None, "invalid", "nope"):
        response = call(api, "GET", "/v1/workflows", token=token)
        assert response.status == 401 and error_code(response) == "UNAUTHENTICATED"


def test_error_envelope_shape() -> None:
    error = call(make_api(), "GET", "/v1/workflows", token=None).body["error"]
    assert set(error) == {"code", "message", "request_id", "details"}
    assert error["request_id"].startswith("req_") and error["details"] == []


def test_request_ids_are_distinct() -> None:
    api = make_api()
    ids = {
        call(api, "GET", "/v1/workflows", token=None).body["error"]["request_id"] for _ in range(3)
    }
    assert len(ids) == 3


# ---- listing


def test_list_starts_with_the_three_predefined_workflows() -> None:
    response = call(make_api(), "GET", "/v1/workflows")
    assert response.status == 200
    assert [w["id"] for w in response.body["data"]] == [
        "wf_trim_text",
        "wf_generate_text",
        "wf_summarize_text",
    ]
    assert response.body["pagination"] == {"limit": 20, "next_cursor": None, "has_more": False}
    assert all(w["type"] == "predefined" and w["version"] == 1 for w in response.body["data"])


def test_new_workflows_are_listed_first() -> None:
    api = make_api()
    created = create(api).body
    ids = [w["id"] for w in call(api, "GET", "/v1/workflows").body["data"]]
    assert ids[0] == created["id"] and len(ids) == 4


def test_list_filters() -> None:
    api = make_api()
    create(api)
    custom = call(api, "GET", "/v1/workflows", query={"type": "custom"}).body["data"]
    assert [w["type"] for w in custom] == ["custom"]
    predefined = call(api, "GET", "/v1/workflows", query={"type": "predefined"}).body["data"]
    assert len(predefined) == 3


def test_paging_through_the_list() -> None:
    api = make_api()
    create(api)
    seen, cursor = [], None
    while True:
        query = {"limit": "2", **({"cursor": cursor} if cursor else {})}
        body = call(api, "GET", "/v1/workflows", query=query).body
        seen += [w["id"] for w in body["data"]]
        cursor = body["pagination"]["next_cursor"]
        if not body["pagination"]["has_more"]:
            break
    assert len(seen) == 4 and len(set(seen)) == 4 and cursor is None


def test_bad_list_parameters_are_400() -> None:
    api = make_api()
    for query in (
        {"limit": "0"},
        {"limit": "101"},
        {"limit": "x"},
        {"type": "other"},
        {"status": "gone"},
        {"cursor": "junk"},
    ):
        response = call(api, "GET", "/v1/workflows", query=query)
        assert response.status == 400 and error_code(response) == "INVALID_REQUEST", query


def test_cursor_from_other_filters_is_refused() -> None:
    api = make_api()
    create(api)
    cursor = call(api, "GET", "/v1/workflows", query={"limit": "1"}).body["pagination"][
        "next_cursor"
    ]
    response = call(
        api, "GET", "/v1/workflows", query={"limit": "1", "cursor": cursor, "type": "custom"}
    )
    assert response.status == 400


# ---- create


def test_create_returns_version_one() -> None:
    response = create(make_api())
    assert response.status == 201
    body = response.body
    assert body["id"].startswith("wf_") and body["version"] == 1
    assert body["type"] == "custom" and body["status"] == "active"
    assert body["steps"][1]["id"] == "tidy_welcome"
    assert set(body) == {
        "id",
        "name",
        "description",
        "type",
        "status",
        "version",
        "created_at",
        "updated_at",
        "input_schema",
        "steps",
        "outputs",
    }


def test_create_defaults_for_optional_fields() -> None:
    body = onboarding()
    del body["description"], body["input_schema"]
    body["steps"][0]["input"]["prompt"] = "hello"
    created = create(make_api(), body).body
    assert created["description"] == "" and created["input_schema"] == {
        "type": "object",
        "properties": {},
    }


def test_create_with_invalid_definition_is_422() -> None:
    body = onboarding()
    body["steps"][1]["input"]["value"] = {"ref": "steps.later.output.text"}
    response = create(make_api(), body)
    assert response.status == 422 and error_code(response) == "VALIDATION_ERROR"
    assert fields(response) == ["steps[1].input.value"]


def test_create_with_bad_body_is_400() -> None:
    api = make_api()
    assert call(api, "POST", "/v1/workflows", b"{oops").status == 400
    assert call(api, "POST", "/v1/workflows", ["list"]).status == 400
    assert call(api, "POST", "/v1/workflows", {**onboarding(), "extra": 1}).status == 400
    assert call(api, "POST", "/v1/workflows", {"name": "no steps"}).status == 400


def test_oversized_body_is_413() -> None:
    response = call(make_api(), "POST", "/v1/workflows", b"x" * (256 * 1024 + 1))
    assert response.status == 413 and error_code(response) == "REQUEST_TOO_LARGE"


# ---- get, update, archive


def test_get_returns_the_full_definition() -> None:
    api = make_api()
    created = create(api).body
    assert call(api, "GET", f"/v1/workflows/{created['id']}").body == created


def test_unknown_ids_are_404() -> None:
    api = make_api()
    for path in ("/v1/workflows/wf_missing", "/v1/workflows/not-an-id", "/v1/nothing"):
        response = call(api, "GET", path)
        assert response.status == 404 and error_code(response) == "RESOURCE_NOT_FOUND"


def test_update_bumps_the_version_and_keeps_history() -> None:
    api = make_api()
    created = create(api).body
    response = call(api, "PATCH", f"/v1/workflows/{created['id']}", {"name": "Renamed"})
    assert response.status == 200
    assert response.body["version"] == 2 and response.body["name"] == "Renamed"
    assert response.body["steps"] == created["steps"]
    again = call(api, "PATCH", f"/v1/workflows/{created['id']}", {"description": "New"})
    assert again.body["version"] == 3


def test_update_is_validated_against_the_whole_definition() -> None:
    api = make_api()
    created = create(api).body
    response = call(
        api,
        "PATCH",
        f"/v1/workflows/{created['id']}",
        {"outputs": {"x": {"ref": "steps.gone.output.text"}}},
    )
    assert response.status == 422 and fields(response) == ["outputs.x"]
    assert call(api, "GET", f"/v1/workflows/{created['id']}").body["version"] == 1


def test_update_body_problems_are_400() -> None:
    api = make_api()
    path = f"/v1/workflows/{create(api).body['id']}"
    assert call(api, "PATCH", path, {}).status == 400
    assert call(api, "PATCH", path, {"id": "wf_x"}).status == 400


def test_predefined_workflows_are_read_only() -> None:
    api = make_api()
    for method, body in (("PATCH", {"name": "x"}), ("DELETE", None)):
        response = call(api, method, "/v1/workflows/wf_trim_text", body)
        assert response.status == 403 and error_code(response) == "FORBIDDEN"


def test_archive_hides_the_workflow_but_keeps_it_readable() -> None:
    api = make_api()
    created = create(api).body
    path = f"/v1/workflows/{created['id']}"
    first = call(api, "DELETE", path)
    assert first.status == 204 and first.body is None and first.body_bytes() == b""
    assert call(api, "DELETE", path).status == 204
    assert call(api, "GET", path).body["status"] == "archived"
    assert created["id"] not in [w["id"] for w in call(api, "GET", "/v1/workflows").body["data"]]
    archived = call(api, "GET", "/v1/workflows", query={"status": "archived"}).body["data"]
    assert [w["id"] for w in archived] == [created["id"]]
    everything = call(api, "GET", "/v1/workflows", query={"status": "all"}).body["data"]
    assert len(everything) == 4


def test_archived_workflows_cannot_be_updated() -> None:
    api = make_api()
    path = f"/v1/workflows/{create(api).body['id']}"
    call(api, "DELETE", path)
    response = call(api, "PATCH", path, {"name": "late"})
    assert response.status == 409 and error_code(response) == "INVALID_STATE"


def test_stored_definitions_are_not_shared_with_callers() -> None:
    api = make_api()
    body = onboarding()
    created = create(api, body).body
    body["steps"][0]["id"] = "changed_after_the_fact"
    created["steps"][0]["id"] = "changed_in_response"
    stored = call(api, "GET", f"/v1/workflows/{created['id']}").body
    assert stored["steps"][0]["id"] == "generate_welcome"
    assert copy.deepcopy(stored)["steps"][0]["id"] == "generate_welcome"


def test_unexpected_failure_becomes_a_500_envelope() -> None:
    api = make_api()
    api._store = None  # type: ignore[assignment]
    response = call(api, "GET", "/v1/workflows")
    assert response.status == 500 and error_code(response) == "INTERNAL_ERROR"
