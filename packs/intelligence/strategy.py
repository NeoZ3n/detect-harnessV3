"""Facilitated local threat modelling and explainable defensive prioritization."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field

from .reports import StrictModel


class Interview(StrictModel):
    title: str = Field(min_length=1, max_length=160)
    architecture: str = Field(default="", max_length=160_000)
    assets: str = Field(min_length=1, max_length=600)
    boundary: str = Field(min_length=1, max_length=600)
    impact: Literal["Moderate", "High", "Critical"]
    reach: Literal["Internal", "Partner", "Public"]
    identity: Literal["Managed", "Mixed", "Unknown"]
    available: list[str] = Field(max_length=32)
    owner: str = Field(default="", max_length=100)


# Each path is a defensive hypothesis. It makes no inference that compromise occurred.
PROFILES = [
    (
        "Identity",
        "identity|sign.?in|oauth|sso|tenant|entra",
        "Suspicious identity access",
        "Spoofing",
        "An unexpected successful sign-in may expose a protected resource.",
        "User → authentication → token issuance → session",
        "SigninLogs",
        "UserPrincipalName, AppDisplayName, ResultType, IPAddress",
        "Establish sign-in baselines and account for approved network changes.",
    ),
    (
        "Control plane",
        r"role|policy|iam|privilege|admin|azurerm|microsoft\.|bicep|subscription",
        "Unreviewed permission change",
        "Elevation of privilege",
        "An access change outside the approved process could grant unexpected privileges.",
        "Administrator → directory operation → permission → role change",
        "AuditLogs",
        "OperationName, InitiatedBy, TargetResources, Result",
        "Reconcile role changes with authorized change tickets. Confirm directory scope.",
    ),
    (
        "Network",
        r"gateway|ingress|public|proxy|https?|internet|load.?balancer|network|firewall|edge",
        "Access crosses a trust boundary",
        "Information disclosure",
        "Unexpected traffic between trust zones could expose private data.",
        "Client → connection → boundary policy → destination",
        "DeviceNetworkEvents",
        "DeviceName, RemoteIP, RemotePort, InitiatingProcessFileName",
        "Confirm endpoint visibility on both sides. Add network flow evidence for unmanaged assets.",
    ),
    (
        "Data",
        r"storage|bucket|s3\b|database|sql|customer|pii|blob|vault|record|object|file",
        "Unexpected resource access",
        "Information disclosure",
        "Access outside the resource owner's approved pattern could expose sensitive records.",
        "Principal → data service → authorization → object read",
        "Resource audit",
        "Principal, operation, resource ID, result, bytes read",
        "Enable service-specific data access auditing. Resolve the native field mapping before drafting.",
    ),
    (
        "Compute",
        r"server|compute|container|linux|windows|endpoint|kubernetes|cluster|workload|laptop|serverless|\bvm\b",
        "Unexpected workload activity",
        "Tampering",
        "Activity outside an approved workload baseline could change service behavior.",
        "Workload → process creation → process identity → resource change",
        "DeviceProcessEvents",
        "DeviceName, FileName, InitiatingProcessFileName, AccountName",
        "Group processes by workload role and document planned upgrades.",
    ),
    (
        "Delivery",
        r"pipeline|repository|deployment|artifact|ci/cd|build|github|devops",
        "Unsigned or unapproved release",
        "Tampering",
        "A production release without matching authorization could change trusted software.",
        "Commit → build → approval → release",
        "Delivery audit",
        "Repository, revision, signer, approver, environment",
        "Join release provenance to production changes and account for emergency releases.",
    ),
    (
        "Audit",
        r"log|audit|monitor|telemetry|siem|sentinel",
        "Unexpected loss of visibility",
        "Repudiation",
        "Missing or late records could prevent investigation of protected operations.",
        "Source → collection → ingestion → alert",
        "Ingestion health",
        "Source, last event time, ingestion time, expected interval",
        "Establish freshness thresholds by source. Document quiet periods and planned downtime.",
    ),
    (
        "Availability",
        r"availability|recovery|backup|critical|production|service|api",
        "Service degradation",
        "Denial of service",
        "Unexplained service failures could disrupt a critical business process.",
        "Request → service → dependency → response",
        "Service health",
        "Service, server errors, latency, availability, region",
        "Set service-level objectives and route health alerts to the responsible team.",
    ),
]


def model(interview: Interview):
    text = "\n".join([interview.assets, interview.boundary, interview.architecture])
    impact = {"Moderate": 1, "High": 2, "Critical": 3}[interview.impact]
    reach = {"Internal": 1, "Partner": 2, "Public": 3}[interview.reach]
    # Extract declarations only. Infrastructure source is never executed or retained.
    terraform = re.findall(r'(?m)^\s*resource\s+"([\w-]+)"\s+"([\w-]+)"', interview.architecture)
    bicep = re.findall(
        r"(?m)^\s*resource\s+([\w-]+)\s+'([\w.\-/]+)(?:@[^']+)?'", interview.architecture
    )
    resources = [f"{t}.{n}" for t, n in terraform] + [f"{t} · {n}" for n, t in bicep]
    rows = []
    for layer, pattern, title, threat, hypothesis, path, telemetry, fields, check in PROFILES:
        m = re.search(pattern, text, re.I)
        default = (
            layer in {"Identity", "Audit"}
            or (layer == "Network" and reach > 1)
            or (layer == "Availability" and impact == 3)
        )
        if not m and not default:
            continue
        available = telemetry in interview.available
        modifier = int(not available) * 2 + int(
            interview.identity != "Managed" and layer in {"Identity", "Control plane"}
        )
        score = impact * reach + modifier
        rows.append(
            dict(
                layer=layer,
                title=title,
                category=threat,
                hypothesis=hypothesis,
                path=path,
                telemetry=telemetry,
                fields=fields,
                check=check,
                available=available,
                score=score,
                basis=(
                    f"Matched “{m[0]}” on input line {text[: m.start()].count(chr(10)) + 1}"
                    if m
                    else "Interview baseline"
                ),
                priority="P1" if score >= 8 else "P2" if score >= 5 else "P3",
                rule="",
                rule_rev=0,
                state="Open",
                owner=interview.owner,
            )
        )
    rows.sort(key=lambda r: -r["score"])
    return {
        "interview": interview.model_dump(exclude={"architecture"}),
        "resources": resources[:60],
        "count": len(resources),
        "ranked": rows,
    }
