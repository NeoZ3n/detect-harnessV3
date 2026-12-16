"""Reviewable starting points. Signals indicate events of interest, never attribution."""

import re
from hashlib import sha256

from .catalog import ABSTRACTION, AUDIT, EVENT_FIELD, TABLES


def signal(key, title, table, event, pattern, noise, triage, **filters):
    event_field = EVENT_FIELD.get(table, "ActionType")
    return dict(
        id=key,
        title=title,
        table=table,
        event=str(event),
        pattern=pattern,
        filters={event_field: event, **filters},
        noise=noise,
        triage=triage,
    )


SIGNALS = [
    signal(
        "ticket",
        "Kerberos service ticket requests",
        "SecurityEvent",
        4769,
        r"\b(?:4769|kerberoast\w*|service ticket|TGS-REQ)\b",
        "Normal service access generates the same event. Use this profile to assess collection only.",
        "Confirm domain controller audit scope. Investigate identity, service and volume in separately validated telemetry.",
    ),
    signal(
        "audit",
        "Security audit log cleared",
        "SecurityEvent",
        1102,
        r"\b1102\b|audit log (?:was )?cleared",
        "Approved system reprovisioning.",
        "Verify the operator, host lifecycle and maintenance records.",
    ),
    signal(
        "account",
        "Windows account creation",
        "SecurityEvent",
        4720,
        r"\b4720\b|created (?:a )?user account",
        "Identity provisioning and service onboarding.",
        "Verify the initiating identity and check the approval ticket.",
    ),
    signal(
        "domain",
        "Domain group membership changed",
        "SecurityEvent",
        4728,
        r"\b4728\b|global group",
        "Approved changes to security groups.",
        "Confirm the target group sensitivity and review the change owner.",
    ),
    signal(
        "service",
        "Windows service installed",
        "SecurityEvent",
        4697,
        r"\b4697\b|service (?:was )?installed",
        "Software distribution and maintenance agents.",
        "Review the host baseline, signing evidence and change window.",
    ),
    signal(
        "mfa",
        "Sign-in interrupted for MFA",
        "SigninLogs",
        "50076",
        r"\b50076\b|MFA (?:is )?required",
        "Ordinary policy challenges can dominate this signal.",
        "Review the interactive sign-in sequence and conditional access results.",
    ),
    signal(
        "risk",
        "Successful high-risk sign-in",
        "SigninLogs",
        "0",
        r"high.risk sign.?in|RiskLevelDuringSignIn",
        "Travel and new trusted devices.",
        "Check risk detections against device and location history.",
        RiskLevelDuringSignIn="high",
    ),
    signal(
        "denied",
        "Conditional access blocked a sign-in",
        "SigninLogs",
        "53003",
        r"\b53003\b|conditional access",
        "Expected access policy enforcement.",
        "Review the policy and client device state before escalating.",
    ),
    signal(
        "consent",
        "Application consent granted",
        "AuditLogs",
        "Consent to application",
        r"consent to application|application consent",
        "Approved application onboarding.",
        "Review publisher verification, consent scope and approval records.",
        Result="success",
    ),
    signal(
        "role",
        "Directory role member added",
        "AuditLogs",
        "Add member to role",
        r"add member to role|role assignment",
        "Planned role activation.",
        "Check the assigned role, time limit, approver and initiating identity.",
        Result="success",
    ),
    signal(
        "policy",
        "Conditional access policy updated",
        "AuditLogs",
        "Update conditional access policy",
        r"update conditional access policy",
        "Scheduled access policy changes.",
        "Compare prior policy and change ticket with the current scope.",
        Result="success",
    ),
    signal(
        "process",
        "Elevated process from a download folder",
        "DeviceProcessEvents",
        "ProcessCreated",
        r"DeviceProcessEvents|ProcessCreated|process creation",
        "Signed installers started by an administrator.",
        "Review the signer, initiating account and deployment record.",
        **{"FolderPath|contains": "Downloads", "ProcessTokenElevation": "TokenElevationTypeFull"},
    ),
    signal(
        "network",
        "Public remote desktop connection",
        "DeviceNetworkEvents",
        "ConnectionSuccess",
        r"DeviceNetworkEvents|remote desktop connection",
        "Approved remote support services.",
        "Verify destination ownership and the approved remote access path.",
        RemotePort=3389,
        RemoteIPType="Public",
    ),
    signal(
        "logon",
        "Successful remote interactive logon",
        "DeviceLogonEvents",
        "LogonSuccess",
        r"DeviceLogonEvents|remote interactive",
        "Approved administrator sessions.",
        "Compare account, remote address and endpoint owner with approved access.",
        LogonType="RemoteInteractive",
    ),
    signal(
        "registry",
        "Registry policy value changed",
        "DeviceRegistryEvents",
        "RegistryValueSet",
        r"DeviceRegistryEvents|RegistryValueSet|registry policy",
        "Endpoint management and policy refreshes.",
        "Check deployment history, previous value and policy owner.",
        **{"RegistryKey|contains": "Policies"},
    ),
]
BY_ID = {s["id"]: s for s in SIGNALS}


def propose(text, selected=""):
    matches = [(s, re.search(s["pattern"], text, re.I)) for s in SIGNALS]
    if selected:
        matches = [(s, m) for s, m in matches if s["id"] == selected]
    if not matches:
        raise ValueError("Select a listed signal.")
    # Prefer the most specific available phrase, then the earliest occurrence.
    sig, span = max(matches, key=lambda p: (len(p[1][0]), -p[1].start()) if p[1] else (0, 0))
    if not span and not selected:
        raise ValueError("No corroborating phrase found. Choose a signal to investigate manually.")
    source = TABLES[sig["table"]]
    event = sig["event"]
    discriminator = EVENT_FIELD.get(sig["table"], "ActionType")
    nodes = [
        dict(
            layer="Evidence",
            label=span[0] if span else "Manual selection",
            confidence="verified" if span else "unknown",
            reference="Input" if span else "Analyst",
        ),
        dict(layer="Behaviour", label=sig["title"], confidence="inferred", reference="Analyst"),
    ]
    if sig["id"] == "ticket":
        nodes.extend(
            dict(layer=layer, label=label, confidence="inferred", reference=ABSTRACTION)
            for layer, label in [
                ("Source", "Multiple clients can produce this ticket request"),
                ("OS", "Windows security service interface"),
                ("Service", "Ticket request service boundary"),
                ("Protocol", "Kerberos service ticket request"),
            ]
        )
    elif sig["table"] in ("SigninLogs", "AuditLogs"):
        nodes.extend(
            dict(layer=l, label=v, confidence="unknown", reference="Analyst")
            for l, v in [
                ("Client", "Application or SDK"),
                ("Operation", event),
                ("Permission", "Confirm assigned scope"),
                ("Resource", "Confirm affected object"),
            ]
        )
    else:
        nodes.append(
            dict(
                layer="Operating system",
                label=source["source"],
                confidence="inferred",
                reference=source["reference"],
            )
        )
    nodes.append(
        dict(
            layer="Telemetry",
            label=f"{sig['table']} · {discriminator} = {event}",
            confidence="inferred",
            reference=AUDIT if sig["id"] == "ticket" else source["reference"],
        )
    )
    return dict(
        signal=sig["id"],
        nodes=nodes,
        evidence=dict(
            sha256=sha256(text.encode()).hexdigest(),
            start=span.start() if span else None,
            end=span.end() if span else None,
            quote=span[0] if span else "",
            length=len(text),
        ),
        hypothesis=f"If {sig['title'].lower()} occurs within monitored scope, "
        f"{sig['table']} should contain a corresponding {discriminator} of {event}.",
        disproof=f"A confirmed instance with complete {source['source']} coverage and no matching row would challenge the hypothesis.",
    )


def fixtures(sig):
    """Create illustrative examples from the published signal before authoring."""
    fields = {k.split("|")[0]: v for k, v in sig["filters"].items()}
    table = sig["table"]
    identity = {
        "SecurityEvent": "Computer",
        "SigninLogs": "UserPrincipalName",
        "AuditLogs": "CorrelationId",
    }.get(table, "DeviceName")
    timestamp = "Timestamp" if table.startswith("Device") else "TimeGenerated"
    fields[timestamp] = "2025-01-01T12:00:00Z"
    variant = dict(fields)
    for key in sig["filters"]:
        field = key.split("|")[0]
        if key.endswith("|contains"):
            fields[field] = "Example/" + fields[field] + "/A"
            variant[field] = "Different/" + variant[field].lower() + "/B"
    benign = dict(fields)
    field = next(reversed(sig["filters"])).split("|")[0]
    benign[field] = {
        "EventID": 4624,
        "RemotePort": 443,
        "ResultType": "0",
        "RiskLevelDuringSignIn": "none",
        "Result": "failure",
        "ProcessTokenElevation": "TokenElevationTypeDefault",
        "RemoteIPType": "Private",
        "LogonType": "Interactive",
        "RegistryKey": "Example/Preferences",
    }.get(field, "Other")
    return [
        dict(kind=kind, provenance="synthetic", row={**row, identity: f"example-{idx}"})
        for idx, (kind, row) in enumerate(
            [("positive", fields), ("variant", variant), ("benign", benign)], 1
        )
    ]
