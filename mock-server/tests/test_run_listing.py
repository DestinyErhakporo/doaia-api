from datetime import timedelta

from doaia_mock.http import HttpResponse

from .helpers import call, error_code, fields, get_run, make_world, new_workflow, start


def ids(response: HttpResponse) -> list[str]:
    return [run["id"] for run in response.body["data"]]


def test_runs_are_listed_newest_first() -> None:
    api, _ = make_world()
    workflow = new_workflow(api)
    made = [start(api, workflow).body["id"] for _ in range(3)]
    response = call(api, "GET", "/v1/runs")
    assert response.status == 200 and ids(response) == made[::-1]
    assert response.body["pagination"] == {"limit": 20, "next_cursor": None, "has_more": False}


def test_paging_through_runs() -> None:
    api, _ = make_world()
    workflow = new_workflow(api)
    made = [start(api, workflow).body["id"] for _ in range(5)]
    seen: list[str] = []
    cursor = None
    while True:
        query = {"limit": "2", **({"cursor": cursor} if cursor else {})}
        page = call(api, "GET", "/v1/runs", query=query)
        seen += ids(page)
        cursor = page.body["pagination"]["next_cursor"]
        if not page.body["pagination"]["has_more"]:
            break
    assert seen == made[::-1] and cursor is None


def test_status_filter_uses_the_state_right_now() -> None:
    api, clock = make_world()
    workflow = new_workflow(api)
    older = start(api, workflow).body["id"]
    clock.advance(10)
    newer = start(api, workflow).body["id"]
    assert ids(call(api, "GET", "/v1/runs", query={"status": "succeeded"})) == [older]
    assert ids(call(api, "GET", "/v1/runs", query={"status": "queued"})) == [newer]
    assert ids(call(api, "GET", "/v1/runs", query={"status": "failed"})) == []


def test_filter_by_workflow_and_the_per_workflow_list() -> None:
    api, _ = make_world()
    first, second = new_workflow(api), new_workflow(api)
    a = start(api, first).body["id"]
    b = start(api, second).body["id"]
    assert ids(call(api, "GET", "/v1/runs", query={"workflow_id": first})) == [a]
    assert ids(call(api, "GET", f"/v1/workflows/{second}/runs")) == [b]


def test_unknown_workflow_filter_is_an_empty_page_but_the_scoped_list_is_404() -> None:
    api, _ = make_world()
    start(api, new_workflow(api))
    empty = call(api, "GET", "/v1/runs", query={"workflow_id": "wf_unknown"})
    assert empty.status == 200 and empty.body["data"] == []
    assert call(api, "GET", "/v1/workflows/wf_unknown/runs").status == 404
    assert call(api, "GET", "/v1/runs", query={"workflow_id": "nonsense"}).status == 400


def test_created_after_and_before() -> None:
    api, clock = make_world()
    workflow = new_workflow(api)
    early = start(api, workflow).body["id"]
    clock.advance(3600)
    late = start(api, workflow).body["id"]
    middle = (clock.now() - timedelta(seconds=1800)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert ids(call(api, "GET", "/v1/runs", query={"created_after": middle})) == [late]
    assert ids(call(api, "GET", "/v1/runs", query={"created_before": middle})) == [early]
    exact = call(api, "GET", "/v1/runs", query={"created_after": "2026-01-02T00:00:00Z"})
    assert len(exact.body["data"]) == 2
    before = call(api, "GET", "/v1/runs", query={"created_before": "2026-01-02T00:00:00Z"})
    assert before.body["data"] == []


def test_bad_list_parameters_are_400() -> None:
    api, _ = make_world()
    for query in (
        {"status": "sleeping"},
        {"created_after": "yesterday"},
        {"limit": "0"},
        {"cursor": "junk"},
    ):
        response = call(api, "GET", "/v1/runs", query=query)
        assert response.status == 400 and error_code(response) == "INVALID_REQUEST", query
    bad_time = call(api, "GET", "/v1/runs", query={"created_before": "soon"})
    assert fields(bad_time) == ["created_before"]


def test_cursor_from_other_filters_is_refused() -> None:
    api, _ = make_world()
    workflow = new_workflow(api)
    for _ in range(3):
        start(api, workflow)
    cursor = call(api, "GET", "/v1/runs", query={"limit": "1"}).body["pagination"]["next_cursor"]
    response = call(
        api, "GET", "/v1/runs", query={"limit": "1", "cursor": cursor, "status": "queued"}
    )
    assert response.status == 400


def test_runs_disappear_after_30_days() -> None:
    api, clock = make_world()
    run_id = start(api, new_workflow(api)).body["id"]
    clock.advance(30 * 86400 - 1)
    assert get_run(api, run_id)["status"] == "succeeded"
    clock.advance(1)
    assert call(api, "GET", f"/v1/runs/{run_id}").status == 404
    assert call(api, "GET", f"/v1/runs/{run_id}/results").status == 404
    assert call(api, "GET", "/v1/runs").body["data"] == []
    assert call(api, "POST", f"/v1/runs/{run_id}/cancel").status == 404
