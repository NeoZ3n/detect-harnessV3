"""Defensive annotation of Attack Flow 2.0 actions, conditions and operators."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field, model_validator

from .reports import StrictModel

EXT = "extension-definition--fb9c968a-745b-4ade-9b25-c324172197f4"
Id = Annotated[str, Field(pattern="^[a-zA-Z0-9_-]{1,95}$")]
Scope = Literal[
    "incident", "campaign", "threat-actor", "malware", "emulation-plan", "attack-tree", "other"
]
SCOPES = {
    "incident",
    "campaign",
    "threat-actor",
    "malware",
    "emulation-plan",
    "attack-tree",
    "other",
}


class Node(StrictModel):
    id: Id
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["action", "condition", "operator"] = "action"
    technique: str = Field(default="", max_length=40)
    detail: str = Field(default="", max_length=1800)
    citation: str = Field(default="", max_length=400)
    operator: Literal["AND", "OR"] = "AND"
    rule: str = Field(default="", max_length=95)
    rule_rev: int = Field(default=0, ge=0)
    x: float = Field(ge=-100_000, le=100_000)
    y: float = Field(ge=-100_000, le=100_000)


class Edge(StrictModel):
    source: Id
    target: Id
    branch: Literal["true", "false", "next"] = "next"


class Scenario(StrictModel):
    title: str = Field(min_length=1, max_length=160)
    scope: Scope = "incident"
    nodes: list[Node] = Field(min_length=1, max_length=120)
    edges: list[Edge] = Field(max_length=400)

    @model_validator(mode="after")
    def references(self):
        by_id = {n.id: n for n in self.nodes}
        seen = set()
        if len(by_id) != len(self.nodes):
            raise ValueError("Each node must have a unique ID.")
        for e in self.edges:
            key = (e.source, e.target, e.branch)
            if (
                e.source not in by_id
                or e.target not in by_id
                or e.source == e.target
                or key in seen
            ):
                raise ValueError("Invalid or repeated connection.")
            if (by_id[e.source].kind == "condition") != (e.branch != "next"):
                raise ValueError("Conditions require a true or false branch.")
            seen.add(key)
        return self


def export_flow(req: Scenario):
    now = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    ids = {n.id: f"attack-{n.kind}--{uuid4()}" for n in req.nodes}
    common = {
        "created": now,
        "modified": now,
        "spec_version": "2.1",
        "extensions": {EXT: {"extension_type": "new-sdo"}},
    }
    parents = {e.target for e in req.edges}
    available = {n.id for n in req.nodes if n.id not in parents and n.kind != "operator"}
    roots = [ids[n.id] for n in req.nodes if n.id in available]
    for _ in req.nodes:
        available.update({e.target for e in req.edges if e.source in available})
    if len(available) != len(req.nodes):
        raise ValueError(
            "Each step must be reachable from a starting action or condition. Remove isolated cycles and connect operators."
        )
    flow = {
        "type": "attack-flow",
        "id": f"attack-flow--{uuid4()}",
        "scope": req.scope,
        "name": req.title,
        "start_refs": roots,
        **common,
    }
    objects = [flow]
    for n in req.nodes:
        sdo = {"type": "attack-" + n.kind, "id": ids[n.id], **common}
        if n.kind == "operator":
            sdo["operator"] = n.operator
        elif n.kind == "action":
            sdo["name"] = n.name
            if n.technique:
                sdo["technique_id"] = n.technique
        details = ([n.name] if n.kind != "action" else []) + [n.detail]
        if any(details):
            sdo["description"] = "\n".join(filter(None, details))
        if n.citation:
            sdo["external_references"] = [
                {"source_name": "Source passage", "description": n.citation}
            ]
        for edge in req.edges:
            if edge.source == n.id:
                key = "effect_refs" if edge.branch == "next" else f"on_{edge.branch}_refs"
                sdo.setdefault(key, []).append(ids[edge.target])
        objects.append(sdo)
    bundle = dict(type="bundle", id=f"bundle--{uuid4()}", objects=objects)
    return dict(
        filename="attack-flow.json", content=json.dumps(bundle, ensure_ascii=False, indent=2)
    )


def clipped(s, limit):
    return s.strip()[:limit] if isinstance(s, str) else ""


def import_flow(text: str):
    try:
        raw = json.loads(text)
        if (
            not isinstance(raw, dict)
            or raw.get("type") != "bundle"
            or not isinstance(raw.get("objects"), list)
        ):
            raise ValueError
        parts = raw["objects"]
        if not all(isinstance(o, dict) for o in parts):
            raise ValueError
        roots = [o for o in parts if o.get("type") == "attack-flow"]
        if len(roots) != 1:
            raise ValueError
        flow = roots[0]
        nodes = []
        edges = []
        for item in parts:
            if item.get("type") not in ("attack-action", "attack-condition", "attack-operator"):
                continue
            kind = item["type"].removeprefix("attack-")
            description = clipped(item.get("description"), 1800)
            name = clipped(item.get("name"), 200)
            if kind != "action" and description:
                name, _, description = description.partition("\n")
            cited = ""
            for ref in item.get("external_references", []):
                if isinstance(ref, dict):
                    cited = clipped(ref.get("description") or ref.get("url"), 400)
                    if cited:
                        break
            idx = len(nodes)
            nodes.append(
                Node(
                    id=item["id"],
                    kind=kind,
                    name=(name or kind.title())[:200],
                    technique=clipped(item.get("technique_id"), 40),
                    detail=description,
                    citation=cited,
                    operator=item.get("operator", "AND"),
                    x=(idx % 3) * 265.0,
                    y=(idx // 3) * 155.0,
                )
            )
            for field, branch in [
                ("effect_refs", "next"),
                ("on_true_refs", "true"),
                ("on_false_refs", "false"),
            ]:
                for target in item.get(field, []):
                    edges.append(Edge(source=item["id"], target=target, branch=branch))
        scope = flow.get("scope", "incident")
        graph = Scenario(
            title=clipped(flow.get("name"), 160) or "Imported scenario",
            nodes=nodes,
            edges=edges,
            scope=scope if scope in SCOPES else "other",
        )
        return graph.model_dump()
    except (ValueError, TypeError, KeyError, RecursionError, AttributeError):
        raise ValueError(
            "Choose a STIX 2.1 bundle containing one Attack Flow, up to 120 nodes and 400 valid connections."
        ) from None
