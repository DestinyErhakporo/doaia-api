import pytest
from pydantic import ValidationError

from doaia import (
    APIValidationError,
    AuthenticationError,
    ForbiddenError,
    InvalidStateError,
    NotFoundError,
    ai_generate,
    data_transform,
    ref,
)

from .support import create_onboarding, make_world


def test_the_three_predefined_workflows_are_there() -> None:
    world = make_world()
    page = world.client.workflows.list()
    assert {w.id for w in page.data} == {"wf_summarize_text", "wf_generate_text", "wf_trim_text"}
    assert all(w.type == "predefined" and w.status == "active" for w in page.data)


def test_a_workflow_goes_from_created_to_archived() -> None:
    world = make_world()
    client = world.client
    created = create_onboarding(client)
    assert created.type == "custom" and created.status == "active" and created.version == 1
    assert client.workflows.get(created.id) == created

    updated = client.workflows.update(created.id, name="Renamed")
    assert updated.version == 2 and updated.name == "Renamed" and updated.steps == created.steps

    assert client.workflows.archive(created.id) is None
    assert client.workflows.get(created.id).status == "archived"
    assert created.id not in {w.id for w in client.workflows.list().data}
    assert created.id in {w.id for w in client.workflows.list(status="archived").data}
    assert created.id in {w.id for w in client.workflows.list(status="all").data}


def test_an_archived_workflow_cannot_be_changed() -> None:
    world = make_world()
    created = create_onboarding(world.client)
    world.client.workflows.archive(created.id)
    with pytest.raises(InvalidStateError) as caught:
        world.client.workflows.update(created.id, name="Too late")
    assert caught.value.status == 409 and caught.value.code == "INVALID_STATE"


def test_predefined_workflows_are_read_only() -> None:
    world = make_world()
    with pytest.raises(ForbiddenError):
        world.client.workflows.update("wf_trim_text", name="Mine now")
    with pytest.raises(ForbiddenError):
        world.client.workflows.archive("wf_trim_text")


def test_an_unknown_workflow_is_not_found_and_carries_a_request_id() -> None:
    world = make_world()
    with pytest.raises(NotFoundError) as caught:
        world.client.workflows.get("wf_missing")
    assert caught.value.status == 404 and (caught.value.request_id or "").startswith("req_")


def test_the_sdk_stops_a_bad_workflow_before_it_reaches_the_server() -> None:
    world = make_world()
    with pytest.raises(ValidationError):
        world.client.workflows.create(
            name="Bad",
            steps=[{"id": "a", "type": "http.request", "input": {}}],
            outputs={"o": ref("steps.a.output.text")},
        )
    with pytest.raises(ValidationError):
        world.client.workflows.create(
            name="n" * 121,
            steps=[ai_generate("a", prompt="hi")],
            outputs={"o": ref("steps.a.output.text")},
        )
    assert world.transport.requests == []


def test_the_server_checks_what_the_sdk_cannot() -> None:
    world = make_world()
    with pytest.raises(APIValidationError) as caught:
        world.client.workflows.create(
            name="Points forward",
            steps=[
                ai_generate("first", prompt=ref("steps.second.output.value")),
                data_transform("second", value="x", operation="trim"),
            ],
            outputs={"o": ref("steps.second.output.value")},
        )
    error = caught.value
    assert error.status == 422 and error.code == "VALIDATION_ERROR"
    assert [d.field for d in error.details] == ["steps[0].input.prompt"]
    assert "not declared earlier" in error.details[0].message
    assert len(world.transport.requests) == 1


def test_listing_pages_through_everything_newest_first() -> None:
    world = make_world()
    made = [create_onboarding(world.client, name=f"Workflow {n}").id for n in range(5)]
    first_page = world.client.workflows.list(limit=3)
    assert len(first_page.data) == 3 and first_page.pagination.has_more
    everything = [w.id for w in world.client.workflows.list_all(page_size=3)]
    assert len(everything) == 8 and len(set(everything)) == 8
    assert everything[:5] == made[::-1]
    custom = [w.id for w in world.client.workflows.list_all(type="custom")]
    assert custom == made[::-1]


def test_a_wrong_api_key_is_refused_and_not_retried() -> None:
    world = make_world()
    client, transport = world.connect(api_key="wrong-key")
    with pytest.raises(AuthenticationError) as caught:
        client.workflows.list()
    assert caught.value.status == 401 and len(transport.requests) == 1
    assert world.time.sleeps == []
