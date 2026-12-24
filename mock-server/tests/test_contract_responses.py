"""The mock against the contract: every documented response, plus checks that the checks work."""

import pytest

from doaia_mock.http import HttpResponse

from .contract.cases import CASES, Case, build_world, run_case
from .contract.coverage import missing_pairs
from .contract.oas import check_response
from .helpers import call, onboarding


@pytest.mark.parametrize("case", CASES, ids=[f"{c.op}-{c.status}-{c.note}" for c in CASES])
def test_the_mock_answers_as_the_contract_says(case: Case) -> None:
    run_case(case)


def test_every_documented_response_has_a_case() -> None:
    assert missing_pairs() == []


def test_a_replayed_run_carries_the_documented_header() -> None:
    world = build_world()
    path = f"/v1/workflows/{world.workflow}/runs"
    sent = {"Idempotency-Key": "contract-001"}
    body = {"input": {"customer_name": "Alex"}}
    first = call(world.api, "POST", path, body, headers=sent)
    replay = call(world.api, "POST", path, body, headers=sent)
    check_response("createRun", first)
    check_response("createRun", replay)
    assert replay.headers.get("Idempotent-Replayed") == "true"


def test_paging_through_every_list_stays_inside_the_contract() -> None:
    world = build_world()
    for op_id, path in (("listWorkflows", "/v1/workflows"), ("listRuns", "/v1/runs")):
        cursor = None
        pages = 0
        while True:
            query = {"limit": "2", **({"cursor": cursor} if cursor else {})}
            page = call(world.api, "GET", path, query=query)
            check_response(op_id, page)
            cursor = page.body["pagination"]["next_cursor"]
            pages += 1
            if not page.body["pagination"]["has_more"]:
                break
        assert pages >= 2


def test_every_response_to_every_workflow_is_valid_not_just_the_first() -> None:
    world = build_world()
    call(world.api, "POST", "/v1/workflows", onboarding())
    listing = call(world.api, "GET", "/v1/workflows", query={"status": "all"})
    check_response("listWorkflows", listing)
    for item in listing.body["data"]:
        check_response("getWorkflow", call(world.api, "GET", f"/v1/workflows/{item['id']}"))


# ---- the checker has to be able to fail, or a green run proves nothing


def good_run() -> HttpResponse:
    world = build_world()
    return call(world.api, "GET", f"/v1/runs/{world.done}")


def test_a_missing_field_is_caught() -> None:
    response = good_run()
    del response.body["workflow_version"]
    with pytest.raises(AssertionError, match="workflow_version"):
        check_response("getRun", response)


def test_a_wrong_type_is_caught() -> None:
    response = good_run()
    response.body["attempt"] = "1"
    with pytest.raises(AssertionError, match="attempt"):
        check_response("getRun", response)


def test_an_unknown_status_value_is_caught() -> None:
    response = good_run()
    response.body["status"] = "sleeping"
    with pytest.raises(AssertionError, match="status"):
        check_response("getRun", response)


def test_a_malformed_timestamp_is_caught() -> None:
    response = good_run()
    response.body["created_at"] = "yesterday"
    with pytest.raises(AssertionError, match="created_at"):
        check_response("getRun", response)


def test_an_undocumented_status_is_caught() -> None:
    response = good_run()
    response.status = 418
    with pytest.raises(AssertionError, match="doesn't document"):
        check_response("getRun", response)


def test_a_body_where_none_is_documented_is_caught() -> None:
    with pytest.raises(AssertionError, match="documents none"):
        check_response("archiveWorkflow", HttpResponse(204, {"unexpected": True}))


def test_a_missing_rate_limit_header_is_caught() -> None:
    world = build_world()
    world.api.arm_failures("rate-limit", 1)
    response = call(world.api, "GET", "/v1/workflows")
    del response.headers["Retry-After"]
    with pytest.raises(AssertionError, match="Retry-After"):
        check_response("listWorkflows", response)
