"""Detection workspace. File exports and optional operator-approved local comparisons."""

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from core.store import digest

from . import catalog, emulator, profiles, rules, targets


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    layer: str = Field(min_length=1, max_length=70)
    label: str = Field(min_length=1, max_length=300)
    confidence: Literal["verified", "inferred", "unknown"]
    reference: str = Field(min_length=1, max_length=500)


def _text(data, key, limit=200, *, optional=False):
    value = data.get(key, "")
    if (
        not isinstance(value, str)
        or len(value) > limit
        or "\0" in value
        or (not optional and not value.strip())
    ):
        raise ValueError(f"Provide {key} as plain text up to {limit} characters.")
    return value.strip()


def _approved(data):
    if data.get("approved") is not True:
        raise ValueError("Explicit approval is required.")


def _enabled(ctx, page):
    if not ctx.enabled(page):
        raise ValueError("A required module is disabled. Enable it in Modules.")


def _record(ctx, rid, kind, rev):
    item = ctx.get(rid)
    if not item or item["kind"] != "detection." + kind:
        raise ValueError("The linked workspace record is unavailable.")
    if type(rev) is not int or rev != item["rev"]:
        raise ValueError("This revision changed. Open the latest version before proceeding.")
    return item


def _save_entry(ctx, data):
    _approved(data)
    entry = catalog.normalize(data.get("entry"))
    rid = data.get("id")
    before = _record(ctx, rid, "entry", data.get("rev")) if rid else None
    history = [e["data"] for e in ctx.list("detection.entry") if e["id"] != rid]
    conflicts = catalog.conflicts(entry, history)
    if conflicts and data.get("acceptConflict") is not True:
        return dict(conflicts=conflicts[:10])
    return ctx.save(
        "detection.entry",
        f"{entry['table']} · {entry['event']}",
        entry,
        rid or None,
        expected=before["rev"] if before else 0,
    )


def _freeze(ctx, data):
    _approved(data)
    text = _text(data, "text", 50000)
    proposal = profiles.propose(text, _text(data, "signal"))
    if proposal["evidence"]["sha256"] != data.get("sha256"):
        raise ValueError("Evidence changed. Rebuild the map.")
    nodes = data.get("nodes")
    if not isinstance(nodes, list) or not 2 <= len(nodes) <= 24:
        raise ValueError("Use 2–24 source-linked nodes.")
    reviewed = [Node.model_validate(node).model_dump() for node in nodes]
    if any(
        n["confidence"] == "verified" and n["reference"] in ("Analyst", "Unknown") for n in reviewed
    ):
        raise ValueError("Provide a citation for every verified node.")
    signal = profiles.BY_ID[proposal["signal"]]
    source = catalog.table(signal["table"])
    rows = rules.clean_fixtures(data.get("rows"), source)
    if {f["kind"] for f in rows} != {"positive", "variant", "benign"}:
        raise ValueError("Reserve a positive, a variant and a benign row before drafting.")
    if len({digest(f["row"]) for f in rows}) != len(rows):
        raise ValueError("Use distinct fixture rows.")
    # Keep the note itself out of project records.
    proposal.update(
        nodes=reviewed,
        hypothesis=_text(data, "hypothesis", 1200),
        disproof=_text(data, "disproof", 1200),
        rows=rows,
        independent=data.get("independent") is True and rows != profiles.fixtures(signal),
        fixtures_sha256=digest(rows),
        table=signal["table"],
        event=signal["event"],
        attempts=0,
        approved=True,
    )
    return ctx.save("detection.map", signal["title"], proposal)


def _proof(ctx, sig, fields, entry_id=None, rev=None):
    gaps = []
    if not entry_id:
        return {
            "gaps": ["Select approved collection evidence for this event and scope."],
            "citation": {},
        }
    _enabled(ctx, "knowledge")
    entry = _record(ctx, entry_id, "entry", rev)
    row = entry["data"]
    if row["table"] != sig["table"] or sig["event"].casefold() != row["event"].casefold():
        raise ValueError("The telemetry record covers a different table or event.")
    if row["visibility"] != "collected" or row["provenance"] != "observed":
        gaps.append("This source needs observed collection evidence.")
    missing = set(fields) - set(row["fields"])
    if missing:
        gaps.append("Missing populated fields — " + ", ".join(sorted(missing)))
    relevant = [r["data"] for r in ctx.list("detection.entry") if r["id"] != entry_id]
    if catalog.conflicts(row, relevant):
        gaps.append("Reconcile conflicting entries for this event and scope.")
    return {"gaps": gaps, "citation": row, "id": entry_id, "rev": rev}


def _compile(ctx, data):
    _enabled(ctx, "review")
    original = _record(ctx, data.get("id"), "map", data.get("rev"))
    m = original["data"]
    if m["attempts"] >= 4:
        raise ValueError("Three revisions were used. Review the evidence and reserve fresh cases.")
    signal = profiles.BY_ID[m["signal"]]
    source = catalog.table(m["table"])
    title = _text(data, "title", 120)
    severity = _text(data, "severity")
    filters = rules.normalize_filters(data.get("filters"), source)
    sigma = rules.build_sigma(signal, title, severity, filters, m["hypothesis"])
    review = rules.review(
        "sigma",
        sigma,
        source,
        m["rows"],
        named=True,
        held_out=m["independent"] and m["attempts"] == 0,
    )
    proof = _proof(ctx, signal, review["fields"], data.get("entry"), data.get("entryRev"))
    blockers = proof["gaps"] + review["issues"]
    if not blockers and not review["results"]:
        blockers.append("No fixture results available.")
    attempt = m["attempts"] + 1
    # Serializing against map revisions prevents two candidates claiming the same blind evaluation.
    ctx.save(
        "detection.map",
        original["title"],
        {**m, "attempts": attempt},
        original["id"],
        expected=original["rev"],
    )
    value = {
        key: m[key]
        for key in (
            "hypothesis",
            "disproof",
            "evidence",
            "nodes",
            "table",
            "event",
            "fixtures_sha256",
            "signal",
        )
    }
    value.update(
        filters=filters,
        sigma=sigma,
        kql=review["kql"],
        severity=severity,
        attempt=attempt,
        map=original["id"],
        review=review,
        telemetry=proof,
        approved=False,
        blockers=blockers,
        triage=signal["triage"],
        noise=signal["noise"],
        funnel={
            "Collection": "Gaps" if proof["gaps"] else "Observed in cited scope",
            "Detection": "Blocked" if blockers else "Local fixtures only",
            "Triage": signal["triage"],
            "Investigation": "Correlate identity, host and change records.",
            "Remediation": "Confirm owner and incident response procedure.",
            "Alert volume": "Unknown",
        },
    )
    value["digest"] = digest([title, value])
    return ctx.save("detection.rule", title, value)


def _verified(ctx, data, approved=True):
    record = _record(ctx, data.get("id"), "rule", data.get("rev"))
    d = record["data"]
    if d["signal"] == "ticket" or (d["table"] == "SecurityEvent" and d["event"] == "4769"):
        raise ValueError(catalog.TGS_GATE)
    if d["approved"] is not approved or d["blockers"]:
        raise ValueError("Select a current package that passed collection and review gates.")
    # The candidate digest covers the original content, before the approval flag was set.
    candidate = {key: value for key, value in d.items() if key != "digest"}
    candidate["approved"] = False
    if d["digest"] != data.get("digest") or d["digest"] != digest([record["title"], candidate]):
        raise ValueError("This package changed. Review its current digest.")
    parent = ctx.get(d["map"])
    if not parent or parent["kind"] != "detection.map" or not parent["data"].get("approved"):
        raise ValueError("The approved parent map is unavailable.")
    m = parent["data"]
    if m["attempts"] != d["attempt"]:
        raise ValueError("A later candidate superseded this package. Review the latest candidate.")
    if (
        m["fixtures_sha256"] != d["fixtures_sha256"]
        or digest(m["rows"]) != d["fixtures_sha256"]
        or any(m[k] != d[k] for k in ("signal", "hypothesis", "disproof", "nodes", "evidence"))
    ):
        raise ValueError("The map or reserved case set changed. Regenerate the package.")
    proof = d["telemetry"]
    current = _proof(
        ctx, profiles.BY_ID[d["signal"]], d["review"]["fields"], proof["id"], proof["rev"]
    )
    if proof != current or current["gaps"]:
        raise ValueError("Collection evidence changed. Regenerate the package.")
    return record, m["rows"]


def _review(ctx, data):
    source = catalog.table(_text(data, "table"))
    text = _text(data, "text", 50000)
    kind = _text(data, "kind")
    if kind not in ("sigma", "kql"):
        raise ValueError("Choose Sigma or KQL.")
    rows = data.get("rows", [])
    rows = rules.clean_fixtures(rows, source) if rows != [] else []
    result = rules.review(kind, text, source, rows)
    entry_id = data.get("entry")
    if entry_id:
        _enabled(ctx, "knowledge")
        entry = _record(ctx, entry_id, "entry", data.get("entryRev"))["data"]
        if entry["table"] != source["name"]:
            raise ValueError("Choose collection evidence for the selected table.")
        if entry["visibility"] != "collected":
            result["issues"].append("Confirm collection in the selected scope.")
        for name in sorted(set(result["fields"]) - set(entry["fields"])):
            result["issues"].append(f"{name} has no populated sample in this scope.")
        result["warnings"].append("Check the event discriminator against the cited evidence.")
    else:
        result["warnings"].append("Collection remains unverified.")
    result.update(
        table=source["name"],
        reference=source["reference"],
        input_sha256=digest(text),
        guidance="Check legitimate activity, duplicate events and field completeness with the service owner.",
    )
    return result


def _render(ctx, data):
    _approved(data)
    record, rows = _verified(ctx, data)
    name, text = targets.render(_text(data, "format"), record, rows)
    return dict(filename=record["id"][:8] + "-" + name, content=text)


def _handoff(ctx, data):
    _approved(data)
    record, _ = _verified(ctx, data)
    plan = targets.handoff(
        record,
        _text(data, "version"),
        data.get("mappings"),
        _text(data, "source", 300),
        _text(data, "notes", 1500, optional=True),
    )
    ctx.save("detection.target", record["title"], plan)
    return dict(
        filename=record["id"][:8] + "-logrhythm-handoff.json", content=json.dumps(plan, indent=2)
    )


def _dispatch(ctx, op, data):
    if op == "catalog":
        page = data.get("page")
        if page not in ("hypothesis", "review", "knowledge", "targets"):
            raise ValueError("Select a detection module.")
        _enabled(ctx, page)
        return dict(
            tables=catalog.TABLES,
            signals=profiles.SIGNALS,
            ticket=catalog.TGS_NOTE,
            references=dict(
                events=catalog.EVENTS,
                audit=catalog.AUDIT,
                logrhythm=targets.LR_DOCS,
                sentinel=targets.ARM_DOCS,
                emulator=targets.EMULATOR,
            ),
            skill=Path(__file__).with_name("SKILL.md").read_text(encoding="utf-8"),
        )
    page = {
        "suggest": "knowledge",
        "save": "knowledge",
        "remove": "knowledge",
        "emulator_preview": "targets",
        "emulator_run": "targets",
        "review": "review",
        "report": "review",
        "export": "targets",
        "handoff": "targets",
    }.get(op, "hypothesis")
    _enabled(ctx, page)
    if op == "suggest":
        return catalog.suggest(_text(data, "table"), _text(data, "text", 50000))
    if op == "save":
        return _save_entry(ctx, data)
    if op == "remove":
        _approved(data)
        item = _record(ctx, data.get("id"), "entry", data.get("rev"))
        ctx.delete(item["id"], expected=item["rev"])
        return {"deleted": True}
    if op == "propose":
        draft = profiles.propose(_text(data, "text", 50000), _text(data, "signal", optional=True))
        return {**draft, "rows": profiles.fixtures(profiles.BY_ID[draft["signal"]])}
    if op == "freeze":
        return _freeze(ctx, data)
    if op == "compile":
        return _compile(ctx, data)
    if op == "approve":
        _approved(data)
        _enabled(ctx, "review")
        item, _ = _verified(ctx, data, False)
        return ctx.save(
            "detection.rule",
            item["title"],
            {**item["data"], "approved": True},
            item["id"],
            expected=item["rev"],
        )
    if op == "share":
        _approved(data)
        item, _ = _verified(ctx, data)
        return ctx.artifact(
            "rule.sigma",
            item["title"],
            item["data"]["sigma"],
            source=item["id"],
            extra={
                "revision": item["rev"],
                "table": item["data"]["table"],
                "sha256": item["data"]["digest"],
                "kql": item["data"]["kql"],
            },
        )
    if op == "gap":
        _approved(data)
        item = _record(ctx, data.get("id"), "rule", data.get("rev"))
        if not item["data"]["blockers"]:
            raise ValueError("There are no collection or review gaps.")
        return ctx.artifact(
            "gap-report", item["title"], "\n".join(item["data"]["blockers"]), source=item["id"]
        )
    if op in ("review", "report"):
        result = _review(ctx, data)
        if op == "review":
            return result
        _approved(data)
        return ctx.artifact(
            "rule-review", result["table"] + " review", json.dumps(result, indent=2)
        )
    if op == "export":
        return _render(ctx, data)
    if op == "emulator_preview":
        if set(data) != {"id", "rev", "digest", "database"}:
            raise ValueError("Select an approved package and an emulator database.")
        record, rows = _verified(ctx, data)
        return emulator.preview(ctx, record, rows, data["database"])
    if op == "emulator_run":
        _approved(data)
        if set(data) != {"ticket", "approved"}:
            raise ValueError("Approve only the previously previewed request.")
        return emulator.run(ctx, data["ticket"], _verified)
    if op == "handoff":
        return _handoff(ctx, data)
    raise ValueError("Unknown detection operation.")


def handle(ctx, op: str, data: dict) -> dict:
    try:
        return _dispatch(ctx, op, data)
    except (ValidationError, TypeError, KeyError, RecursionError, UnicodeError):
        raise ValueError("Review the required fields, input types and source citations.") from None
