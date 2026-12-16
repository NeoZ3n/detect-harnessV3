"""Pure file adapters. These functions have no credentials or deployment path."""

import json
import re
from uuid import NAMESPACE_URL, uuid5

from .catalog import TABLES

LR_DOCS = "https://developers.exabeam.com/logrhythm-siem/docs"
ARM_DOCS = "https://learn.microsoft.com/en-us/azure/templates/microsoft.securityinsights/alertrules"
EMULATOR = "https://learn.microsoft.com/en-us/azure/data-explorer/kusto-emulator-overview"


def _string(value):
    # ARM expressions start with [. Escape a literal leading bracket in template strings.
    return "[" + value if value.startswith("[") else value


def sentinel(title, data):
    if TABLES[data["table"]]["platform"] != "Sentinel":
        raise ValueError(
            "This table has a Defender hunting target. Choose a Sentinel source for ARM."
        )
    rule_id = str(uuid5(NAMESPACE_URL, "deforge/sentinel/" + data["digest"]))
    properties = dict(
        displayName=_string(title),
        enabled=False,
        description=_string(data["hypothesis"][:1000]),
        severity={"critical": "High"}.get(data["severity"], data["severity"].title()),
        query=data["kql"],
        queryFrequency="PT1H",
        queryPeriod="PT1H",
        triggerOperator="GreaterThan",
        triggerThreshold=0,
        suppressionEnabled=False,
        suppressionDuration="PT1H",
        eventGroupingSettings={"aggregationKind": "SingleAlert"},
    )
    # This is the extension-resource form scoped to an existing workspace.
    resource = {
        "type": "Microsoft.OperationalInsights/workspaces/providers/alertRules",
        "apiVersion": "2024-03-01",
        "name": "[concat(parameters('workspace'), '/Microsoft.SecurityInsights/" + rule_id + "')]",
        "kind": "Scheduled",
        "properties": properties,
    }
    return {
        "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
        "contentVersion": "1.0.0.0",
        "parameters": {"workspace": {"type": "string"}},
        "resources": [resource],
    }


def document(title, d):
    coverage = d["telemetry"]
    findings = d["review"]
    proof = coverage.get("citation", {})
    return "\n".join(
        [
            "# " + title,
            "",
            "## Objective",
            d["hypothesis"],
            "",
            "## Counterevidence",
            d["disproof"],
            "",
            "## Scope",
            f"Table: `{d['table']}`",
            f"Event: {d['event']}",
            f"Fields: {', '.join(findings['fields'])}",
            f"Severity: {d['severity']}",
            f"Classification: {findings['label']}",
            f"Scope: {proof.get('scope', 'unknown')}",
            f"Source: {proof.get('source', 'unknown')} · {proof.get('date', 'undated')}",
            TABLES[d["table"]]["reference"],
            "",
            "## Detection logic",
            "```kusto",
            d["kql"],
            "```",
            "",
            "## Benign activity",
            d["noise"],
            "",
            "## Triage",
            d["triage"],
            "",
            "## Readiness",
            *[f"- {key} — {value}" for key, value in d["funnel"].items()],
            "",
            "## Local fixture results",
            *[
                f"- Row {s['index']} · {s['kind']} · {s['provenance']} · {'pass' if s['passed'] else 'fail'}"
                for s in findings["results"]
            ],
            "",
            "This summary covers local comparisons. Emulator receipts are separate. Verify behaviour in the intended tenant.",
            "Review alert volume and ownership before enabling a rule.",
            "",
            "## Provenance",
            "Approved package SHA-256",
            d["digest"],
            "Evidence SHA-256",
            d["evidence"]["sha256"],
            *[
                f"- {n['layer']} — {n['label']} ({n['confidence']}) · {n['reference']}"
                for n in d["nodes"]
            ],
        ]
    )


def fixture_script(data, cases):
    """Produce an inert datatable script, with identifiers from the fixed schema."""
    fields = data["review"]["fields"]
    cols = TABLES[data["table"]]["fields"]
    declarations = ", ".join(f"{field}:{cols[field]}" for field in fields)
    values = []
    for idx, item in enumerate(cases):
        values.append(
            ", ".join(
                [
                    str(idx + 1),
                    json.dumps(item["kind"]),
                    *(json.dumps(item["row"][k], ensure_ascii=False) for k in fields),
                ]
            )
        )
    predicate = data["kql"].split("| where ", 1)[1]
    return (
        "// Local Kusto emulator comparison. Uses only the provided rows.\n"
        f"datatable(CaseId:int, Kind:string, {declarations}) [\n  "
        + ",\n  ".join(values)
        + '\n]\n| extend Expected = Kind != "benign"\n| extend Matched = ('
        + predicate
        + ")\n| project CaseId, Kind, Expected, Matched, Passed = Expected == Matched\n| order by CaseId asc"
    )


def handoff(record, version, mappings, source, notes):
    fields = record["data"]["review"]["fields"]
    if not re.fullmatch(r"\d{1,3}\.\d{1,3}(?:\.\d{1,5}){0,2}", version):
        raise ValueError("Supply a numeric LogRhythm version such as 7.26.")
    if not isinstance(mappings, dict) or set(mappings) != set(fields):
        raise ValueError("Supply a LogRhythm metadata mapping for every rule field.")
    names = [mappings[key] for key in fields]
    if any(
        not isinstance(v, str) or not re.fullmatch(r"[\w .()/-]{1,100}", v) or not v.strip()
        for v in names
    ):
        raise ValueError(
            "Enter target metadata names using letters, numbers and common separators."
        )
    if len({v.strip().casefold() for v in names}) != len(names):
        raise ValueError("Resolve ambiguous metadata mappings before export.")
    data = record["data"]
    return dict(
        format="deforge-logrhythm-analyst-handoff-v1",
        title=record["title"],
        deployment="Manual translation required. No AIE import or API compatibility claim.",
        version=version,
        source=source,
        reference=LR_DOCS,
        severity=data["severity"],
        rule_id=record["id"],
        revision=record["rev"],
        digest=data["digest"],
        match="all",
        fields=[
            dict(
                input=key.split("|")[0],
                metadata=mappings[key.split("|")[0]],
                operator=key.partition("|")[2] or "equals",
                value=v,
            )
            for key, v in data["filters"].items()
        ],
        checks=[
            "Confirm log source and MPE parsing",
            "Verify type and case semantics",
            "Compare reserved variants and benign events in the local deployment",
        ],
        triage=data["triage"],
        analyst_notes=notes,
    )


def render(kind, record, cases):
    title, d = record["title"], record["data"]
    if kind == "sigma":
        return "sigma.yml", d["sigma"]
    if kind == "kql":
        return (
            "defender-hunting.kql"
            if TABLES[d["table"]]["platform"] == "Defender"
            else "sentinel.kql"
        ), d["kql"]
    if kind == "sentinel":
        return "sentinel-disabled.json", json.dumps(sentinel(title, d), indent=2)
    if kind == "markdown":
        return "readme.md", document(title, d)
    if kind == "fixture":
        return "local-fixtures.kql", fixture_script(d, cases)
    raise ValueError("Select an available export format.")
