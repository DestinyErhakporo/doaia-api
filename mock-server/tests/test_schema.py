from doaia_mock.schema import check_schema, validate_instance


def test_supported_schema_passes() -> None:
    schema = {
        "type": "object",
        "properties": {"age": {"type": "integer", "minimum": 0, "maximum": 150}},
        "required": ["age"],
    }
    assert check_schema(schema, "input_schema", root=True) == []


def test_root_type_must_be_object() -> None:
    found = check_schema({"type": "string"}, "input_schema", root=True)
    assert [d["field"] for d in found] == ["input_schema.type"]


def test_unsupported_keyword_is_rejected_not_ignored() -> None:
    schema = {"type": "object", "properties": {"code": {"type": "string", "pattern": "^a"}}}
    found = check_schema(schema, "input_schema", root=True)
    assert [d["field"] for d in found] == ["input_schema.properties.code.pattern"]
    assert "Unsupported keyword" in found[0]["message"]


def test_array_type_is_not_supported() -> None:
    schema = {"type": "object", "properties": {"tags": {"type": "array"}}}
    found = check_schema(schema, "input_schema", root=True)
    assert [d["field"] for d in found] == ["input_schema.properties.tags.type"]


def test_bad_keyword_values_are_reported() -> None:
    schema = {"type": "object", "required": "name", "properties": {"n": {"minLength": -1}}}
    fields = [d["field"] for d in check_schema(schema, "s", root=True)]
    assert "s.required" in fields and "s.properties.n.minLength" in fields


def test_instance_required_and_types() -> None:
    schema = {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}
    assert validate_instance({"name": "Alex"}, schema, "input") == []
    assert [d["field"] for d in validate_instance({}, schema, "input")] == ["input.name"]
    assert [d["field"] for d in validate_instance({"name": 3}, schema, "input")] == ["input.name"]


def test_instance_limits_and_enum() -> None:
    schema = {
        "type": "object",
        "properties": {
            "word": {"type": "string", "minLength": 2, "maxLength": 4},
            "n": {"type": "integer", "minimum": 1, "maximum": 3},
            "mode": {"enum": ["a", "b"]},
        },
    }
    assert validate_instance({"word": "abc", "n": 2, "mode": "a"}, schema, "i") == []
    bad = validate_instance({"word": "a", "n": 9, "mode": "z"}, schema, "i")
    assert sorted(d["field"] for d in bad) == ["i.mode", "i.n", "i.word"]


def test_booleans_are_not_numbers() -> None:
    schema = {"type": "object", "properties": {"n": {"type": "integer"}}}
    assert validate_instance({"n": True}, schema, "i") != []
