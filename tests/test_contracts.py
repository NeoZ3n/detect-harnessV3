"""Validate the portable examples and the boundaries between core and packs."""

import ast
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from bundles import load
from core.store import digest

ROOT = Path(__file__).resolve().parents[1]


def test_example_contracts_and_revision_hashes():
    sample = ROOT / "examples" / "handoff"
    for path in [*ROOT.glob("contracts/*.schema.json"), sample / "types.schema.json"]:
        Draft202012Validator.check_schema(json.loads(path.read_bytes()))
    schema = Draft202012Validator(
        json.loads((ROOT / "contracts" / "decision.schema.json").read_bytes())
    )
    example = json.loads((sample / "fixture.json").read_bytes())
    plan = load()
    for key in ("input", "masked"):
        plan.check_type(plan.input_type, example[key])
    for step, key in [(0, "extract"), (1, "compose"), (1, "edit")]:
        plan.check_type(plan.steps[step].output_type, example[key])
    for name, decision in json.loads((sample / "decisions.json").read_bytes()).items():
        schema.validate(decision)
        assert decision["sha256"] == digest(example["compose" if name == "initial" else "edit"])
        assert not schema.is_valid(decision | {"decision": "maybe"})


def test_core_never_imports_pack_or_example_code_directly():
    for path in (ROOT / "core").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_bytes())):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            assert not any(n.partition(".")[0] in {"packs", "examples"} for n in names), path
