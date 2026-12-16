"""Local intelligence and defensive strategy operations for the shared workspace."""

from __future__ import annotations

import json
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field, ValidationError

from .campaign import Search, timeline
from .graph import Scenario, export_flow, import_flow
from .reports import Document, StrictModel, read_report
from .strategy import Interview, model

Text = Annotated[str, Field(max_length=2000)]
Tiny = Annotated[str, Field(max_length=300)]


class Passage(StrictModel):
    id: Tiny
    page: int = Field(ge=1, le=120)
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    quote: Text
    label: Tiny
    explicit: list[Tiny] = Field(max_length=10)
    inferred: list[Tiny] = Field(max_length=20)
    cves: list[Tiny] = Field(max_length=10)
    command: bool
    check: Tiny


class Report(StrictModel):
    title: Tiny
    source: Text
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    is_pdf: bool
    pages: int
    characters: int
    hits: int
    passages: list[Passage] = Field(min_length=1, max_length=120)


class Reference(StrictModel):
    source: Tiny
    name: Text
    locator: Text


class Sighting(StrictModel):
    day: str = Field(pattern=r"^\d{4}-\d\d-\d\d$")
    kind: Tiny
    text: Text
    count: int = Field(ge=1)
    references: list[Reference] = Field(min_length=1, max_length=4)


class Audit(StrictModel):
    source: Tiny
    name: Text
    scanned: int
    matched: int
    undated: int
    outside: int
    state: Tiny


class Campaign(StrictModel):
    query: Tiny
    start: Tiny
    end: Tiny
    events: list[Sighting] = Field(max_length=500)
    status: list[Audit] = Field(max_length=150)
    omitted: list[Tiny] = Field(max_length=10)
    truncated: bool
    status_truncated: bool


class PlanItem(StrictModel):
    title: Tiny
    layer: Tiny
    hypothesis: Text
    path: Tiny
    telemetry: Tiny
    fields: Tiny
    check: Text
    available: bool
    priority: Literal["P1", "P2", "P3"]
    score: int = Field(ge=1, le=12)
    category: Tiny
    state: Literal["Open", "Planned", "In progress", "Reviewed", "Deferred"]
    basis: Tiny
    rule: Tiny
    rule_rev: int = Field(ge=0)
    owner: Tiny


class Strategy(StrictModel):
    interview: Interview
    ranked: list[PlanItem] = Field(min_length=1, max_length=32)
    resources: list[Tiny] = Field(max_length=60)
    count: int


class Mutation(StrictModel):
    id: str | None = Field(default=None, max_length=80)
    rev: int | None = Field(default=None, ge=1)
    value: dict


class FlowImport(StrictModel):
    text: str = Field(min_length=1, max_length=1_500_000)


class Ref(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    rev: int = Field(ge=1)
    approved: Literal[True]


KINDS = {
    "report": ("reports", Report, "evidence.text"),
    "scenario": ("scenario", Scenario, "attack-flow"),
    "campaign": ("campaign", Campaign, "campaign.timeline"),
    "strategy": ("strategy", Strategy, "strategy.plan"),
}


def require(ctx, page):
    if not ctx.enabled(page):
        raise ValueError("Enable this module before continuing.")


def masked_copy(ctx, kind, obj):
    """Batch mask only presentation fields. Keep structural keys and identifiers intact."""
    values = []

    def add(d, *keys):
        for key in keys:
            if d.get(key):
                values.append((d, key))

    if kind == "report":
        add(obj, "title", "source")
        for p in obj["passages"]:
            add(p, "quote", "label", "check")
    if kind == "campaign":
        add(obj, "query")
        for e in obj["events"]:
            add(e, "text")
            for ref in e["references"]:
                add(ref, "name", "locator")
        for a in obj["status"]:
            add(a, "name")
    if kind == "strategy":
        obj["interview"].pop("architecture", None)
        add(obj["interview"], "boundary", "title", "assets", "owner")
        for item in obj["ranked"]:
            add(item, "owner")
    if kind == "scenario":
        add(obj, "title")
        for n in obj["nodes"]:
            add(n, "name", "detail", "citation")
    separator = "\n" + str(uuid4()) + "\n"
    masked = ctx.mask(separator.join(d[k] for d, k in values)).split(separator)
    if len(masked) != len(values):
        raise ValueError("Unable to mask this record. Split it into smaller pieces.")
    for (d, k), v in zip(values, masked, strict=True):
        d[k] = v
    return obj


def _handle(ctx, op, data):
    if op in {"delete", "artifact"}:
        ref = Ref.model_validate(data)
        item = ctx.get(ref.id)
        key = item["kind"].removeprefix("intel.") if item else ""
        if key not in KINDS or item["kind"] != "intel." + key or item["rev"] != ref.rev:
            raise ValueError("Choose a current intelligence record.")
        require(ctx, KINDS[key][0])
        if op == "delete":
            ctx.delete(item["id"], expected=ref.rev)
            return {"deleted": True}
        d = item["data"]
        if key == "scenario":
            content = export_flow(Scenario.model_validate(d))["content"]
        elif key == "report":
            content = "\n\n".join(f"[{p['id']}] {p['quote']}" for p in d["passages"])
        else:
            content = json.dumps(d, ensure_ascii=False, indent=2)
        return ctx.artifact(
            KINDS[key][2],
            item["title"],
            content,
            source=KINDS[key][0],
            extra={"record": ref.id, "revision": ref.rev},
        )
    if op.startswith("save_") and (key := op[5:]) in KINDS:
        page, schema, _ = KINDS[key]
        require(ctx, page)
        edit = Mutation.model_validate(data)
        kind = "intel." + key
        if edit.id is not None:
            old = ctx.get(edit.id)
            if not old or old["kind"] != kind or edit.rev != old["rev"]:
                raise ValueError("Refresh and select the latest revision.")
        value = schema.model_validate(edit.value).model_dump()
        value = masked_copy(ctx, key, value)
        schema.model_validate(value)
        if key in ("strategy", "scenario"):
            rules = {
                r["id"]: r for r in ctx.list("detection.rule") if r["data"].get("approved") is True
            }
            for n in value.get("nodes", value.get("ranked", [])):
                rule = rules.get(n["rule"])
                if n["rule"] and (not rule or rule["rev"] != n["rule_rev"]):
                    raise ValueError(
                        "A linked rule changed. Review or remove its link before saving."
                    )
        title = (
            value["interview"]["title"]
            if key == "strategy"
            else value["query"]
            if key == "campaign"
            else value["title"]
        )
        return ctx.save(kind, title, value, edit.id, expected=edit.rev if edit.id else 0)

    if op == "read":
        require(ctx, "reports")
        return read_report(Document.model_validate(data))
    if op == "timeline":
        require(ctx, "campaign")
        req = Search.model_validate(data)
        if req.reports:
            require(ctx, "reports")
        return timeline(ctx, req)
    if op == "model":
        require(ctx, "strategy")
        return model(Interview.model_validate(data))
    if op == "project_flow":
        require(ctx, "scenario")
        return Scenario.model_validate(data).model_dump()
    if op == "import_flow":
        require(ctx, "scenario")
        return import_flow(FlowImport.model_validate(data).text)
    if op == "export_flow":
        require(ctx, "scenario")
        if data.get("approved") is not True:
            raise ValueError("Confirm export first.")
        return export_flow(Scenario.model_validate(data.get("value")))
    raise ValueError("Unknown intelligence operation.")


def handle(ctx, op: str, data: dict) -> dict:
    try:
        return _handle(ctx, op, data)
    except ValidationError:
        raise ValueError(
            "Check the required fields, dates, length limits and graph connections."
        ) from None
    except (RecursionError, OverflowError):
        raise ValueError("This file is too complex. Use a smaller excerpt.") from None
