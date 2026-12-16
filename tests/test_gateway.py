import json
from dataclasses import replace
from pathlib import Path

import pytest

from bundles import load
from core.gateway import Gateway, InvalidOutput, Refusal

ORACLE = json.loads(
    (Path(__file__).resolve().parents[1] / "examples/handoff/fixture.json").read_bytes()
)


@pytest.fixture
def gateway():
    return Gateway(load())


def test_gateway_uses_only_authorized_inputs(gateway):
    masked = gateway.prepare("extract", None)
    assert masked == ORACLE["masked"] == {"text": gateway.preview()}
    assert masked["text"].count("[PERSON_1]") == 2
    for marker in ("Mira", "mira@", "press-07", "DEMO_ONLY_381"):
        assert marker not in str(masked)
    first = gateway.dispatch("extract", masked, "normal", 1)
    assert first == {"code": "ok", "tokens": 200, "cost": 400}
    facts = gateway.result("extract", first["code"])
    assert facts == ORACLE["extract"]
    second = gateway.prepare("compose", facts)
    assert second == facts and second is not facts
    receipt = gateway.dispatch("compose", second, "normal", 1)
    assert receipt == {"code": "ok", "tokens": 300, "cost": 600}
    assert gateway.result("compose", receipt["code"]) == ORACLE["compose"]


def test_repair_limit_and_refusal(gateway):
    masked = gateway.prepare("extract", None)
    for attempt in (1, 2, 3):
        receipt = gateway.dispatch("extract", masked, "invalid", attempt)
        with pytest.raises(InvalidOutput):
            gateway.result("extract", receipt["code"])
    with pytest.raises(ValueError):
        gateway.dispatch("extract", masked, "invalid", 4)
    refusal = gateway.dispatch("extract", masked, "refusal", 1)
    with pytest.raises(Refusal):
        gateway.result("extract", refusal["code"])
    repair = gateway.dispatch("extract", masked, "repair", 1)
    with pytest.raises(InvalidOutput):
        gateway.result("extract", repair["code"])
    assert gateway.dispatch("extract", masked, "repair", 2)["code"] == "ok"


def test_gate_failure_scenario_produces_schema_valid_result(gateway):
    facts = gateway.prepare("compose", ORACLE["extract"])
    receipt = gateway.dispatch("compose", facts, "gate", 1)
    brief = gateway.result("compose", receipt["code"])
    with pytest.raises(ValueError):
        gateway.gate(brief)


@pytest.mark.parametrize("key", ["compose", "edit"])
def test_synthetic_edit_is_an_independent_copy(gateway, key):
    brief = gateway.edit(key)
    assert brief == ORACLE[key]
    gateway.gate(brief)
    brief["actions"].append("Extra")
    assert gateway.edit(key) == ORACLE[key]


@pytest.mark.parametrize(
    "payload",
    [
        {"summary": "", "actions": ["ok"]},
        {"summary": "ready", "actions": []},
        {"summary": "ready", "actions": ["ok"], "unknown": 1},
        {"summary": "ready", "actions": ["Send now", " send   NOW "]},
        {"summary": "ready", "actions": ["Send now", "send NOW"]},
        {"summary": "Mira Example", "actions": ["ok"]},
        {"summary": "ready", "actions": ["press-07"]},
        {"summary": "email real@example.test", "actions": ["ok"]},
        {"summary": "ready", "actions": ["password=hidden"]},
        {"summary": "ready", "actions": ["DEMO_ONLY_381"]},
        {"summary": "ready", "actions": ["line\nbreak"]},
        {"summary": "ready", "actions": ["invisible\u200bcontrol"]},
    ],
)
def test_gate_applies_schema_and_policy(gateway, payload):
    with pytest.raises(ValueError) as err:
        gateway.gate(payload)
    assert "hidden" not in str(err.value)


def test_unclassified_or_modified_requests_are_denied(gateway):
    for payload in (
        ORACLE["input"],
        {**ORACLE["masked"], "metadata": {"key": "do_not_send"}},
        {"text": ORACLE["masked"]["text"] + " do_not_send"},
        {"text": "token=do_not_send"},
    ):
        with pytest.raises(ValueError) as err:
            gateway.dispatch("extract", payload, "normal", 1)
        assert "do_not_send" not in str(err.value)
    for step_id, payload in [
        ("extract", ORACLE["input"]),
        ("compose", {**ORACLE["extract"], "next_action": "password=do_not_send"}),
        ("compose", {**ORACLE["extract"], "status": "unrecognized"}),
        ("validate", ORACLE["compose"]),
        ("other", None),
    ]:
        with pytest.raises(ValueError) as err:
            gateway.prepare(step_id, payload)
        assert "do_not_send" not in str(err.value)
    with pytest.raises(ValueError):
        gateway.edit("input")
    with pytest.raises(ValueError):
        gateway.result("extract", "other")


def test_masker_failure_never_leaks_source(gateway):
    def explode(payload):
        raise RuntimeError(payload["text"])

    plan = gateway.workflow
    for mask in (explode, lambda payload: payload):
        changed = replace(plan, bundle=replace(plan.bundle, mask=mask))
        with pytest.raises(ValueError) as err:
            Gateway(changed).prepare("extract", None)
        assert "Mira" not in str(err.value)
        assert "DEMO_ONLY_381" not in str(err.value)


def test_unavailable_price_blocks_dispatch(gateway):
    plan = gateway.workflow
    request = gateway.prepare("extract", None)
    roles = {**plan.bundle.roles, "reader": replace(plan.bundle.roles["reader"], cost=None)}
    changed = replace(plan, bundle=replace(plan.bundle, roles=roles))
    with pytest.raises(ValueError, match="price"):
        Gateway(changed).dispatch("extract", request, "normal", 1)
