import pytest

from doaia import ai_generate, ai_summarize, data_transform, ref
from doaia.models import WorkflowCreateRequest

from .spec import example


def test_ref_builds_a_reference_object() -> None:
    assert ref("input.customer_name") == {"ref": "input.customer_name"}
    assert ref("steps.a.output.text") == {"ref": "steps.a.output.text"}


@pytest.mark.parametrize(
    "bad", ["", "input", "input.Name", "steps.a.text", "steps.a.output", "somewhere else"]
)
def test_ref_refuses_a_path_the_contract_would_refuse(bad: str) -> None:
    with pytest.raises(ValueError, match="not a valid reference"):
        ref(bad)


def test_builders_only_send_what_was_given() -> None:
    assert ai_generate("g", prompt="hi") == {
        "id": "g",
        "type": "ai.generate",
        "input": {"prompt": "hi"},
    }
    assert ai_summarize("s", text="long text") == {
        "id": "s",
        "type": "ai.summarize",
        "input": {"text": "long text"},
    }
    assert ai_summarize("s", text="t", max_words=5)["config"] == {"max_words": 5}
    assert data_transform("t", value="x", operation="trim")["config"] == {"operation": "trim"}


def test_builders_rebuild_the_contract_example_exactly() -> None:
    sample = example("WorkflowCreateExample")
    steps = [
        ai_generate(
            "generate_welcome",
            prompt=ref("input.customer_name"),
            instruction="Write a two-sentence welcome message for the customer named in the prompt.",
        ),
        data_transform(
            "tidy_welcome", value=ref("steps.generate_welcome.output.text"), operation="trim"
        ),
    ]
    request = WorkflowCreateRequest(
        name=sample["name"],
        description=sample["description"],
        input_schema=sample["input_schema"],
        steps=steps,  # type: ignore[arg-type]
        outputs={"welcome_message": ref("steps.tidy_welcome.output.value")},  # type: ignore[dict-item]
    )
    assert request.to_json() == sample
