import copy
from collections.abc import Callable
from typing import Any

from doaia_mock.errors import ApiError
from doaia_mock.validation import (
    check_create_shape,
    check_update_shape,
    parse_body,
    validate_definition,
)

from .helpers import onboarding


def problems(definition: dict[str, Any]) -> list[dict[str, str]]:
    return validate_definition(**definition)


def fields(definition: dict[str, Any]) -> list[str]:
    return [item["field"] for item in problems(definition)]


def raises_400(action: Callable[[], object]) -> ApiError:
    try:
        action()
    except ApiError as error:
        assert error.status == 400 and error.code == "INVALID_REQUEST"
        return error
    raise AssertionError("expected a 400")


def test_valid_definition_has_no_problems() -> None:
    assert problems(onboarding()) == []


def test_duplicate_step_id() -> None:
    definition = onboarding()
    definition["steps"][1]["id"] = "generate_welcome"
    assert "steps[1].id" in fields(definition)


def test_forward_reference_is_rejected() -> None:
    definition = onboarding()
    definition["steps"][0]["input"]["prompt"] = {"ref": "steps.tidy_welcome.output.value"}
    found = problems(definition)
    assert found[0]["field"] == "steps[0].input.prompt"
    assert "not declared earlier" in found[0]["message"]


def test_step_cannot_reference_itself() -> None:
    definition = onboarding()
    definition["steps"][0]["input"]["prompt"] = {"ref": "steps.generate_welcome.output.text"}
    assert "steps[0].input.prompt" in fields(definition)


def test_unknown_step_and_wrong_output_field() -> None:
    definition = onboarding()
    definition["steps"][1]["input"]["value"] = {"ref": "steps.nope.output.text"}
    assert "unknown step" in problems(definition)[0]["message"]
    definition["steps"][1]["input"]["value"] = {"ref": "steps.generate_welcome.output.value"}
    assert "has one output field, 'text'" in problems(definition)[0]["message"]


def test_unknown_input_field() -> None:
    definition = onboarding()
    definition["steps"][0]["input"]["prompt"] = {"ref": "input.missing"}
    assert "no field 'missing'" in problems(definition)[0]["message"]


def test_plain_string_is_a_literal_not_a_reference() -> None:
    definition = onboarding()
    definition["steps"][0]["input"]["prompt"] = "input.customer_name"
    assert problems(definition) == []


def test_unsupported_step_type() -> None:
    definition = onboarding()
    definition["steps"][0]["type"] = "http.request"
    assert fields(definition) == ["steps[0].type"]


def test_data_transform_needs_a_known_operation() -> None:
    definition = onboarding()
    definition["steps"][1]["config"] = {"operation": "reverse"}
    assert fields(definition) == ["steps[1].config.operation"]
    del definition["steps"][1]["config"]
    assert fields(definition) == ["steps[1].config"]


def test_summarize_max_words_limits() -> None:
    definition = copy.deepcopy(onboarding())
    definition["steps"] = [
        {"id": "s", "type": "ai.summarize", "input": {"text": "x"}, "config": {"max_words": 0}}
    ]
    definition["outputs"] = {"out": {"ref": "steps.s.output.summary"}}
    assert fields(definition) == ["steps[0].config.max_words"]


def test_step_limits() -> None:
    definition = onboarding()
    definition["steps"] = []
    assert "steps" in fields(definition)
    definition["steps"] = [
        {
            "id": f"s{i}",
            "type": "data.transform",
            "input": {"value": "x"},
            "config": {"operation": "trim"},
        }
        for i in range(21)
    ]
    assert "steps" in fields(definition)


def test_outputs_must_be_reference_objects() -> None:
    definition = onboarding()
    definition["outputs"] = {"welcome_message": "steps.tidy_welcome.output.value"}
    assert fields(definition) == ["outputs.welcome_message"]
    definition["outputs"] = {}
    assert fields(definition) == ["outputs"]


def test_name_and_description_limits() -> None:
    definition = onboarding()
    definition["name"] = ""
    definition["description"] = "x" * 1001
    assert fields(definition) == ["name", "description"]


def test_body_must_be_a_json_object() -> None:
    raises_400(lambda: parse_body(b""))
    raises_400(lambda: parse_body(b"{not json"))
    raises_400(lambda: parse_body(b"[1, 2]"))
    assert parse_body(b'{"a": 1}') == {"a": 1}


def test_top_level_shape_problems_are_400() -> None:
    error = raises_400(lambda: check_create_shape({"name": 5, "steps": [], "extra": 1}))
    assert {d["field"] for d in error.details} == {"name", "extra", "outputs"}
    raises_400(lambda: check_update_shape({}))
    raises_400(lambda: check_update_shape({"steps": "no"}))
    check_update_shape({"name": "ok"})
