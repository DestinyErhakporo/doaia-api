import pytest

from doaia import DoaiaError, Run, WorkflowSummary

from .fakes import Server, client_for, reply
from .spec import example

SUMMARIES = example("WorkflowListExample")["data"]
RUNS = example("RunListExample")["data"]


def workflow_page(index: int, more: bool, cursor: str | None) -> dict[str, object]:
    return {
        "data": [SUMMARIES[index]],
        "pagination": {"limit": 1, "next_cursor": cursor, "has_more": more},
    }


def run_page(index: int, more: bool, cursor: str | None) -> dict[str, object]:
    return {
        "data": [RUNS[index]],
        "pagination": {"limit": 1, "next_cursor": cursor, "has_more": more},
    }


def test_every_workflow_across_every_page() -> None:
    server = Server(
        reply(200, workflow_page(0, True, "c1")),
        reply(200, workflow_page(1, True, "c2")),
        reply(200, workflow_page(0, False, None)),
    )
    found = list(client_for(server).workflows.list_all(page_size=1, type="custom", status="all"))
    assert len(found) == 3 and all(isinstance(item, WorkflowSummary) for item in found)
    assert [r.url.params.get("cursor") for r in server.requests] == [None, "c1", "c2"]
    for request in server.requests:
        assert request.url.params["limit"] == "1" and request.url.params["type"] == "custom"
        assert request.url.params["status"] == "all"


def test_pages_are_fetched_only_as_they_are_needed() -> None:
    server = Server(
        reply(200, workflow_page(0, True, "c1")), reply(200, workflow_page(1, False, None))
    )
    items = client_for(server).workflows.list_all()
    first = next(items)
    assert first.id == SUMMARIES[0]["id"] and len(server.requests) == 1
    assert [item.id for item in items] == [SUMMARIES[1]["id"]] and len(server.requests) == 2


def test_an_empty_list_is_one_request_and_no_items() -> None:
    body = {"data": [], "pagination": {"limit": 20, "next_cursor": None, "has_more": False}}
    server = Server(reply(200, body))
    assert list(client_for(server).workflows.list_all()) == [] and len(server.requests) == 1


def test_a_server_that_promises_more_without_a_cursor_is_an_error() -> None:
    server = Server(reply(200, workflow_page(0, True, None)))
    with pytest.raises(DoaiaError, match="no new cursor"):
        list(client_for(server).workflows.list_all())


def test_a_cursor_that_never_changes_cannot_loop_forever() -> None:
    server = Server(
        reply(200, workflow_page(0, True, "same")),
        reply(200, workflow_page(1, True, "same")),
        reply(200, workflow_page(0, True, "same")),
    )
    with pytest.raises(DoaiaError, match="no new cursor"):
        list(client_for(server).workflows.list_all())
    assert len(server.requests) == 2


def test_every_run_across_every_page_with_filters() -> None:
    server = Server(reply(200, run_page(0, True, "r1")), reply(200, run_page(1, False, None)))
    found = list(client_for(server).runs.list_all(page_size=1, status="failed", workflow_id="wf_1"))
    assert len(found) == 2 and all(isinstance(item, Run) for item in found)
    for request in server.requests:
        assert request.url.path == "/v1/runs"
        assert (
            request.url.params["status"] == "failed" and request.url.params["workflow_id"] == "wf_1"
        )
    assert [r.url.params.get("cursor") for r in server.requests] == [None, "r1"]


def test_every_run_of_one_workflow_across_every_page() -> None:
    server = Server(reply(200, run_page(0, True, "r1")), reply(200, run_page(1, False, None)))
    found = list(
        client_for(server).workflows.runs_all(
            "wf_customer_onboarding", page_size=1, status="queued"
        )
    )
    assert len(found) == 2
    assert all(r.url.path == "/v1/workflows/wf_customer_onboarding/runs" for r in server.requests)
    assert all(r.url.params["status"] == "queued" for r in server.requests)
