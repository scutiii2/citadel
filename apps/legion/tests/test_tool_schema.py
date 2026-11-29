from copy import deepcopy

from src.gateway.conversation.tool_schema import model_schema


def test_model_schema_removes_ui_hints_only_from_schema_nodes():
    schema = {
        "input": "textarea",
        "properties": {
            "input": {"type": "string", "input": "password", "default": {"input": "keep"}},
            "nested": {"items": {"anyOf": [{"input": "range", "type": "integer"}]}},
            "discriminator": {"type": "array", "items": {"discriminator": {"propertyName": "type"}, "oneOf": []}},
        },
        "$defs": {"input": {"input": "tags", "type": "array"}},
        "examples": [{"input": "keep"}],
    }
    original = deepcopy(schema)
    assert model_schema(schema) == {
        "properties": {
            "input": {"type": "string", "default": {"input": "keep"}},
            "nested": {"items": {"anyOf": [{"type": "integer"}]}},
            "discriminator": {"type": "array", "items": {"oneOf": []}},
        },
        "$defs": {"input": {"type": "array"}},
        "examples": [{"input": "keep"}],
    }
    assert schema == original
