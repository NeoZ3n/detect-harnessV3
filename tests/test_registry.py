from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from bundles import load
from core import registry
from core.registry import parse, validate
from examples.handoff import BUNDLE

RAW = (Path(__file__).resolve().parents[1] / "examples/handoff/workflow.yaml").read_bytes()


def test_bundled_definition_is_pinned_and_resolves_types():
    workflow = load()
    assert (workflow.id, workflow.fixture_id) == ("handoff", "print-room")
    assert workflow.version == "0.1.0" and workflow.title == "Print room handoff"
    assert workflow.limits.max_tokens == 3000
    assert len(workflow.digest) == 64 and load().digest == workflow.digest
    assert workflow.steps[0].role == "reader"
    assert workflow.steps[1].max_repairs == 2
    assert [step.kind for step in workflow.steps] == ["agent", "agent", "gate", "approval"]
    assert "Mira" not in repr(workflow)
    with pytest.raises(TypeError):
        load("../fixture.json")


@pytest.mark.parametrize("missing", ["roles", "checks"])
def test_missing_registrations_are_denied(missing):
    with pytest.raises(ValueError, match=missing[:-1]):
        validate(RAW, replace(BUNDLE, **{missing: {}}))


@pytest.mark.parametrize("cost", [None, False, -2, 1001])
def test_unpriced_or_unbounded_roles_are_denied(cost):
    changed = replace(BUNDLE.roles["reader"], cost=cost)
    with pytest.raises(ValueError, match="price"):
        validate(RAW, replace(BUNDLE, roles={**BUNDLE.roles, "reader": changed}))


def test_changed_fixture_is_rejected_before_loading(monkeypatch):
    original = Path.read_bytes

    def edited(path):
        content = original(path)
        return content + b" " if path.name == "fixture.json" else content

    monkeypatch.setattr(Path, "read_bytes", edited)
    with pytest.raises(ValueError, match="bundle_changed"):
        registry.load(BUNDLE)


@pytest.mark.parametrize(
    ("source", "reason"),
    [
        (b"invalid: \xff", "encoding"),
        (b"x" * 65537, "size"),
        (b"id: one\nid: two", "duplicate_key"),
        (b"steps: [{id: x, id: y}]", "duplicate_key"),
        (b"id: &number 1\nsteps: [*number]", "alias"),
        (b"id: !demo value", "tag"),
        (b"<<: {id: one}", "merge"),
        (b"1: 2", "key"),
        (b"time: 2025-01-01", "json"),
        (b"time: 2025-13-40", "yaml"),
        (b"id: one\n---\nid: two", "yaml"),
        (b"steps: [", "yaml"),
    ],
)
def test_unsafe_or_ambiguous_workflow_is_rejected(source, reason):
    with pytest.raises(ValueError, match=reason):
        parse(source)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda w: w.update(extra="secret123"), "schema"),
        (lambda w: w["steps"][0].update(url="https://example.test/secret123"), "schema"),
        (lambda w: w["steps"][0].update(max_repairs=4), "schema"),
        (lambda w: w["steps"][0].update(kind="http"), "schema"),
        (lambda w: w["steps"][-1].update(id="review\n"), "schema"),
        (lambda w: w["steps"][0].update(id="input"), "step_id"),
        (lambda w: w["steps"][1].update(id="extract"), "step_id"),
        (lambda w: w["steps"][0].update(role="other"), "role"),
        (lambda w: w["steps"][0].update(role="writer"), "role"),
        (lambda w: w["steps"][1].update(source="validate"), "source"),
        (lambda w: w["steps"][2].update(check="other"), "check"),
        (lambda w: w["steps"][0].update(output_type="handoff.facts@2"), "type"),
        (lambda w: w["steps"][1].update(input_type="handoff.note@1"), "type"),
        (lambda w: w["steps"][2].update(output_type="handoff.note@1"), "type"),
        (lambda w: w["steps"].pop(), "order"),
        (lambda w: w["steps"].reverse(), "order"),
        (lambda w: w["limits"].update(max_calls=0), "schema"),
        (lambda w: w["limits"].update(max_tokens=True), "schema"),
    ],
)
def test_invalid_plans_fail_before_run(change, reason):
    source = yaml.safe_load(RAW)
    change(source)
    with pytest.raises(ValueError, match=reason) as err:
        validate(yaml.safe_dump(source).encode(), BUNDLE)
    assert "secret123" not in str(err.value)
