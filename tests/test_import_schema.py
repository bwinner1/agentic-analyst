"""The Import plan schema: portable to strict structured outputs, and its cross-field rules."""

import pytest

pydantic = pytest.importorskip("pydantic")

from import_helpers import plan_dict, signal  # noqa: E402
from timenet_import.schema import ImportPlan  # noqa: E402


def _objects(node, path="$"):
    """Every JSON-schema object node, with where it is."""
    if isinstance(node, dict):
        if node.get("type") == "object":
            yield path, node
        for key, value in node.items():
            yield from _objects(value, f"{path}.{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from _objects(value, f"{path}[{i}]")


def test_schema_follows_the_strict_structured_output_rules():
    schema = ImportPlan.model_json_schema()
    for path, node in _objects(schema):
        assert node.get("additionalProperties") is False, path
        assert set(node.get("required", [])) == set(node.get("properties", {})), f"{path}: every field required"
    text = str(schema)
    for unsupported in ("minLength", "maxLength", "minimum", "maximum", "default"):
        assert f"'{unsupported}'" not in text, unsupported


def test_schema_has_no_recursion():
    schema = ImportPlan.model_json_schema()
    defs = schema.get("$defs", {})

    def refs(node):
        if isinstance(node, dict):
            if "$ref" in node:
                yield node["$ref"].split("/")[-1]
            for value in node.values():
                yield from refs(value)
        elif isinstance(node, list):
            for value in node:
                yield from refs(value)

    def reachable(name, seen):
        for ref in refs(defs[name]):
            assert ref not in seen, f"{name} refers back to {ref}"
            reachable(ref, seen | {ref})

    for name in defs:
        reachable(name, {name})


def test_base_plan_is_valid():
    assert ImportPlan.model_validate(plan_dict()).outcome == "import"


@pytest.mark.parametrize("changes, expected", [
    ({"time": {"parse": "format"}}, "time.format is required"),
    ({"time": {"format": "%Y"}}, "time.format is required"),
    ({"time": None}, "needs time"),
    ({"signals": []}, "at least one signal"),
    ({"outcome": "not_time_series"}, "needs an outcome_reason"),
    ({"aggregate_rows": True}, "aggregate is required"),
    ({"signals": [signal("n", "c", aggregate="sum")]}, "need aggregate_rows true"),
    ({"aggregate_rows": True, "signals": [signal("n", "c", kind="categorical", aggregate="count_distinct")]},
     "a count is numeric"),
    ({"aggregate_rows": True, "signals": [signal("n", "c", aggregate="count_rows")]}, "column is null exactly"),
    ({"signals": [signal("a", "x"), signal("a", "y")]}, "unique"),
    ({"signals": [signal("a", "x", unit="kW", unit_label="kW")]}, "not both"),
    ({"dataset": {"dataset_id": "Local/Test"}}, "lowercase"),
    ({"dataset": {"license": "OTHER"}}, "needs license_url"),
    ({"layout": {"header_row": 2}}, "above first_data_row"),
    ({"row_filters": [{"column": "c", "operator": "in", "values": []}]}, "wrong number of values"),
    ({"row_filters": [{"column": "c", "operator": "matches", "values": ["("]}]}, "invalid regular expression"),
    ({"clarifications": [{"question": "q", "options": ["a"], "assumed": "b"}]}, "one of its options"),
])
def test_cross_field_rules(changes, expected):
    with pytest.raises(pydantic.ValidationError, match=expected):
        ImportPlan.model_validate(plan_dict(**changes))


def test_not_time_series_needs_no_layout_or_signals():
    plan = ImportPlan.model_validate(plan_dict(
        outcome="not_time_series", outcome_reason="No column holds a time.", layout=None, time=None,
        signals=[], dataset=None))
    assert plan.signals == []


def test_unknown_keys_are_rejected():
    with pytest.raises(pydantic.ValidationError, match="Extra inputs"):
        ImportPlan.model_validate(plan_dict(extra_field=1))
