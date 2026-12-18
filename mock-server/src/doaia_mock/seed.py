"""The three predefined workflows. They exist only in the mock, as example data."""

from __future__ import annotations

from typing import Any

SEED_CREATED_AT = "2026-01-01T00:00:00Z"


def predefined_workflows() -> list[dict[str, Any]]:
    return [
        {
            "id": "wf_summarize_text",
            "name": "Summarize text",
            "description": "Summarizes the supplied text.",
            "input_schema": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
            "steps": [
                {
                    "id": "summarize",
                    "type": "ai.summarize",
                    "input": {"text": {"ref": "input.text"}},
                }
            ],
            "outputs": {"summary": {"ref": "steps.summarize.output.summary"}},
        },
        {
            "id": "wf_generate_text",
            "name": "Generate text",
            "description": "Generates text from a prompt.",
            "input_schema": {
                "type": "object",
                "properties": {"prompt": {"type": "string"}},
                "required": ["prompt"],
            },
            "steps": [
                {
                    "id": "generate",
                    "type": "ai.generate",
                    "input": {"prompt": {"ref": "input.prompt"}},
                }
            ],
            "outputs": {"text": {"ref": "steps.generate.output.text"}},
        },
        {
            "id": "wf_trim_text",
            "name": "Trim text",
            "description": "Removes whitespace from both ends of a value.",
            "input_schema": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
            "steps": [
                {
                    "id": "trim",
                    "type": "data.transform",
                    "input": {"value": {"ref": "input.text"}},
                    "config": {"operation": "trim"},
                }
            ],
            "outputs": {"text": {"ref": "steps.trim.output.value"}},
        },
    ]
