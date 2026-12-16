"""Validate the linear workflow subset and pin an explicitly registered bundle."""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, ValidationError
from referencing import Registry

_ROOT = Path(__file__).resolve().parents[1]
_SCHEMA = _ROOT / "contracts/workflow.schema.json"
_LOCAL_ONLY = Registry()  # Never retrieve an external schema over the network.


class _SyntaxError(ValueError):
    """Safe, fixed messages from our reader, independent of untrusted YAML."""


class _Loader(yaml.SafeLoader):
    def compose_node(self, parent, index):
        event = self.peek_event()
        if event.anchor is not None:
            raise _SyntaxError("workflow_alias")
        if event.tag is not None:
            raise _SyntaxError("workflow_tag")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            if key_node.value == "<<":
                raise _SyntaxError("workflow_merge")
            key = self.construct_object(key_node, deep=deep)
            if type(key) is not str:
                raise _SyntaxError("workflow_key")
            if key in result:
                raise _SyntaxError("workflow_duplicate_key")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def parse(raw: bytes) -> dict:
    if len(raw) > 65536:
        raise ValueError("workflow_size")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("workflow_encoding") from None
    try:
        doc = yaml.load(text, Loader=_Loader)
    except _SyntaxError:
        raise
    except (yaml.YAMLError, RecursionError, OverflowError, ValueError, AttributeError):
        raise ValueError("workflow_yaml") from None
    try:
        json.dumps(doc, allow_nan=False, ensure_ascii=False).encode()
    except (TypeError, ValueError, RecursionError):
        raise ValueError("workflow_json") from None
    return doc


class Limits(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    max_calls: int
    max_tokens: int
    max_cost_microusd: int


class Step(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    id: str
    kind: str
    source: str
    input_type: str
    output_type: str
    role: str | None = None
    max_repairs: int = 0
    check: str | None = None


@dataclass(frozen=True)
class Role:
    input_type: str
    output_type: str
    tokens: int
    cost: int
    request_sha256: str
    respond: Callable[[str], dict]

    def require_price(self):
        if not (
            type(self.tokens) is int
            and 0 < self.tokens <= 500
            and type(self.cost) is int
            and 0 <= self.cost <= 1000
        ):
            raise ValueError("workflow_price")


@dataclass(frozen=True)
class Bundle:
    directory: Path
    title: str
    namespace: str
    major: int
    data_sha256: str
    roles: Mapping[str, Role]
    checks: Mapping[str, tuple[str, Callable[[dict], None]]]
    mask: Callable[[dict], dict]
    edits: tuple[str, ...]


@dataclass(frozen=True)
class Workflow:
    id: str
    version: str
    input_type: str
    limits: Limits
    steps: tuple[Step, ...]
    digest: str
    title: str
    fixture_id: str
    source: str = field(repr=False)
    edits: dict = field(repr=False)
    bundle: Bundle = field(repr=False)
    validators: dict[str, Draft202012Validator] = field(repr=False)

    def check_type(self, name: str, payload: dict):
        if name not in self.validators or not self.validators[name].is_valid(payload):
            raise ValueError("artifact_schema")


def _types(bundle: Bundle, data: bytes) -> dict[str, Draft202012Validator]:
    schema = json.loads(data)
    definitions = schema["$defs"]
    return {
        f"{bundle.namespace}.{name}@{bundle.major}": Draft202012Validator(
            {"$defs": definitions, "$ref": f"#/$defs/{name}"}, registry=_LOCAL_ONLY
        )
        for name, spec in definitions.items()
        if spec.get("type") == "object"
    }


def validate(raw: bytes, bundle: Bundle, *, validators=None) -> dict:
    data = parse(raw)
    schema = Draft202012Validator(json.loads(_SCHEMA.read_bytes()), registry=_LOCAL_ONLY)
    if not schema.is_valid(data):
        raise ValueError("workflow_schema")
    # JSON Schema's '$' may also match immediately before a trailing newline.
    identifiers = [data["version"], *(s["id"] for s in data["steps"])]
    if any("\n" in value for value in identifiers):
        raise ValueError("workflow_schema")
    try:
        limits = Limits.model_validate(data["limits"])
        steps = tuple(Step.model_validate(s) for s in data["steps"])
    except ValidationError:
        raise ValueError("workflow_schema") from None
    if validators is None:
        validators = _types(bundle, (bundle.directory / "types.schema.json").read_bytes())
    if [s.kind for s in steps] != ["agent"] * (len(steps) - 2) + ["gate", "approval"]:
        raise ValueError("workflow_order")
    if data["id"] != bundle.namespace:
        raise ValueError("workflow_id")
    previous, expected = "input", data["input_type"]
    seen = {previous}
    for step in steps:
        if step.id in seen:
            raise ValueError("workflow_step_id")
        if step.source != previous:
            raise ValueError("workflow_source")
        if step.input_type != expected or any(
            name not in validators for name in (step.input_type, step.output_type)
        ):
            raise ValueError("workflow_type")
        if step.kind == "agent":
            role = bundle.roles.get(step.role)
            if not role or (step.input_type, step.output_type) != (
                role.input_type,
                role.output_type,
            ):
                raise ValueError("workflow_role")
            role.require_price()
        else:
            if step.input_type != step.output_type:
                raise ValueError("workflow_type")
            if step.kind == "gate":
                check = bundle.checks.get(step.check)
                if not check or check[0] != step.input_type:
                    raise ValueError("workflow_check")
        seen.add(step.id)
        previous, expected = step.id, step.output_type
    return dict(
        id=data["id"],
        version=data["version"],
        input_type=data["input_type"],
        steps=steps,
        limits=limits,
    )


def _digest(parts: list[bytes]) -> str:
    return sha256(b"".join(sha256(part).digest() for part in parts)).hexdigest()


def load(bundle: Bundle) -> Workflow:
    """Read only the three registered data files. Reject edits before parsing references."""
    data = [
        (bundle.directory / name).read_bytes().replace(b"\r\n", b"\n")
        for name in ("workflow.yaml", "types.schema.json", "fixture.json")
    ]
    if _digest(data) != bundle.data_sha256:
        raise ValueError("bundle_changed")
    raw, types, fixture = data
    validators = _types(bundle, types)
    definition = validate(raw, bundle, validators=validators)
    # Bind a restart to the exact validation, masking, scripted provider and price policy.
    policy = [
        _SCHEMA,
        _ROOT / "contracts/decision.schema.json",
        Path(__file__),
        Path(__file__).with_name("gateway.py"),
        bundle.directory / "__init__.py",
    ]
    digest = _digest([*data, *(p.read_bytes().replace(b"\r\n", b"\n") for p in policy)])
    sample = json.loads(fixture)
    workflow = Workflow(
        **definition,
        digest=digest,
        title=bundle.title,
        bundle=bundle,
        validators=validators,
        fixture_id=sample["id"],
        source=sample["input"]["text"],
        edits={key: sample[key] for key in bundle.edits},
    )
    workflow.check_type(workflow.input_type, sample["input"])
    return workflow
