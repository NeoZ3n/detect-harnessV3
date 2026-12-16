"""Seed schemas and operator-approved, field-level evidence for Microsoft telemetry."""

import json
import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AD = "https://learn.microsoft.com/en-us/azure/azure-monitor/reference/tables/"
MDE = "https://learn.microsoft.com/en-us/defender-xdr/advanced-hunting-"
EVENTS = "https://learn.microsoft.com/en-us/azure/sentinel/windows-security-event-id-reference"
AUDIT = "https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-4769"
ABSTRACTION = "https://specterops.io/blog/2020/02/06/capability-abstraction/"
TGS_GATE = (
    "Event 4769 records routine Kerberos service ticket requests. The event alone "
    "cannot establish malicious activity. This collection indicator supports a gap "
    "report only. A detection needs independently validated context."
)
TGS_NOTE = (
    TGS_GATE + " Confirm domain controller ticket auditing and the effective collection "
    "rule. Both Common and Minimal omit this event."
)


def _source(name, source, requirements, fields, aliases, asim, service, category):
    endpoint = name.startswith("Device")
    ref = MDE + name.lower() + "-table" if endpoint else AD + name.lower()
    columns = dict.fromkeys(fields.split(), "string")
    if endpoint:
        columns.update(
            Timestamp="datetime",
            DeviceId="string",
            DeviceName="string",
            ActionType="string",
            ReportId="long",
            InitiatingProcessFileName="string",
            InitiatingProcessAccountName="string",
            InitiatingProcessCommandLine="string",
        )
    else:
        columns["TimeGenerated"] = "datetime"
    for key in {"EventID", "RemotePort", "LocalPort", "ProcessId"} & columns.keys():
        columns[key] = "int" if key in ("EventID", "RemotePort", "LocalPort") else "long"
    if name == "SecurityEvent":
        columns["LogonType"] = "int"
    for key in {"InitiatedBy", "TargetResources", "AdditionalFields"} & columns.keys():
        columns[key] = "dynamic"
    return dict(
        name=name,
        platform="Defender" if endpoint else "Sentinel",
        source=source,
        requirements=requirements,
        fields=columns,
        sigma=aliases,
        asim=asim,
        reference=ref,
        service=service,
        category=category,
    )


_TABLES = [
    _source(
        "SecurityEvent",
        "Windows Security",
        "Confirm Windows Security Events via AMA, audit policy, DCR scope and event IDs.",
        "Computer EventID Account SubjectUserName TargetUserName TargetAccount Activity "
        "IpAddress ServiceName LogonType CommandLine NewProcessName "
        "ParentProcessName EventData Status WorkstationName",
        {"Image": "NewProcessName", "ParentImage": "ParentProcessName", "User": "Account"},
        {"SrcIpAddr": "IpAddress", "TargetUsername": "TargetUserName"},
        "security",
        "",
    ),
    _source(
        "SigninLogs",
        "Entra ID sign-ins",
        "Route interactive sign-ins to this workspace and confirm the relevant sign-in category.",
        "UserPrincipalName UserId AppDisplayName IPAddress ResultType ResultDescription "
        "ConditionalAccessStatus ClientAppUsed AuthenticationRequirement Location RiskLevelDuringSignIn",
        {"User": "UserPrincipalName", "SourceIp": "IPAddress"},
        {"SrcIpAddr": "IPAddress", "TargetUsername": "UserPrincipalName"},
        "signinlogs",
        "",
    ),
    _source(
        "AuditLogs",
        "Entra ID directory operations",
        "Enable directory audit diagnostics and check operation names and success values.",
        "OperationName ActivityDisplayName Category Result ResultReason InitiatedBy "
        "TargetResources LoggedByService AADOperationType CorrelationId",
        {"Operation": "OperationName"},
        {"Operation": "OperationName"},
        "auditlogs",
        "",
    ),
    _source(
        "DeviceProcessEvents",
        "Endpoint process creation",
        "Onboard devices to Defender for Endpoint and check process event coverage.",
        "FileName FolderPath ProcessCommandLine ProcessId AccountName AccountDomain "
        "SHA1 SHA256 ProcessIntegrityLevel ProcessTokenElevation",
        {
            "Image": "FolderPath",
            "CommandLine": "ProcessCommandLine",
            "User": "AccountName",
            "ParentImage": "InitiatingProcessFileName",
        },
        {"TargetProcessCommandLine": "ProcessCommandLine", "ActorUsername": "AccountName"},
        "",
        "process_creation",
    ),
    _source(
        "DeviceNetworkEvents",
        "Endpoint network connections",
        "Verify endpoint sensor coverage and local and remote address visibility.",
        "LocalIP RemoteIP RemoteUrl LocalPort RemotePort Protocol RemoteIPType LocalIPType",
        {"DestinationIp": "RemoteIP", "DestinationPort": "RemotePort", "SourceIp": "LocalIP"},
        {"DstIpAddr": "RemoteIP", "DstPortNumber": "RemotePort", "SrcIpAddr": "LocalIP"},
        "",
        "network_connection",
    ),
    _source(
        "DeviceLogonEvents",
        "Endpoint authentication",
        "Onboard endpoints and confirm logon types and account identifiers are populated.",
        "AccountName AccountDomain RemoteIP LogonType FailureReason Protocol RemoteDeviceName",
        {"User": "AccountName", "SourceIp": "RemoteIP"},
        {"TargetUsername": "AccountName", "SrcIpAddr": "RemoteIP"},
        "",
        "logon",
    ),
    _source(
        "DeviceRegistryEvents",
        "Endpoint registry operations",
        "Confirm RegistryValueSet and related events match the onboarded OS and sensor scope.",
        "RegistryKey RegistryValueName RegistryValueData RegistryValueType "
        "PreviousRegistryValueData PreviousRegistryKey",
        {"Details": "RegistryValueData"},
        {"RegistryKey": "RegistryKey"},
        "",
        "registry_set",
    ),
]
TABLES = {s["name"]: s for s in _TABLES}


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    table: str
    event: str = Field(min_length=1, max_length=150)
    scope: str = Field(min_length=1, max_length=160)
    source: str = Field(min_length=1, max_length=500)
    date: date
    provenance: Literal["documented", "observed", "inferred"]
    visibility: Literal["collected", "available", "invisible"]
    fields: list[str] = Field(min_length=1, max_length=64)
    prerequisite: str = Field(max_length=500, default="")
    mapping: str = Field(max_length=500, default="")


def table(name):
    if name not in TABLES:
        raise ValueError("Select a supported telemetry table.")
    return TABLES[name]


def normalize(entry):
    row = Entry.model_validate(entry)
    metadata = table(row.table)
    if row.date > date.today():
        raise ValueError("The evidence date must be today or earlier.")
    if row.visibility == "collected" and row.provenance != "observed":
        raise ValueError("Use observed evidence to mark a source as collected.")
    if set(row.fields) - metadata["fields"].keys():
        raise ValueError("Choose fields from the selected table schema.")
    if row.table == "SecurityEvent" and not re.fullmatch(r"\d{1,5}", row.event):
        raise ValueError("Specify the numeric Windows event ID.")
    row.fields = sorted(set(row.fields))
    return row.model_dump(mode="json")


EVENT_FIELD = {"SecurityEvent": "EventID", "SigninLogs": "ResultType", "AuditLogs": "OperationName"}


def suggest(name, text):
    """Extract names and event discriminators. Never keep sample rows or document bodies."""
    source = table(name)
    key = EVENT_FIELD.get(name, "ActionType")
    if not 0 < len(text) <= 50000:
        raise ValueError("Paste a sample or an excerpt of up to 50,000 characters.")
    if text.lstrip().startswith(("{", "[")):
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            raise ValueError("Use one JSON object or an array of objects.") from None
        rows = data if isinstance(data, list) else [data]
        if not rows or len(rows) > 300 or any(not isinstance(r, dict) for r in rows):
            raise ValueError("Use 1–300 JSON objects from one event type.")
        events = {str(r.get(key, "")).strip() for r in rows}
        if len(events) > 1:
            raise ValueError("Separate event types into individual samples.")
        event = next(iter(events))
        fields = [k for k in source["fields"] if all(r.get(k) not in (None, "") for r in rows)]
        unknown = sorted({k for r in rows for k in r if k not in source["fields"]})[:20]
        return dict(
            fields=fields,
            event=event[:150],
            unknown=unknown,
            provenance="observed",
            count=len(rows),
            visibility="available",
        )
    words = set(re.findall(r"\b[A-Za-z][A-Za-z0-9_]{0,64}\b", text))
    return dict(
        fields=sorted(words & source["fields"].keys()),
        event="",
        unknown=[],
        count=0,
        provenance="documented",
        visibility="available",
    )


def conflicts(entry, history):
    return [
        row
        for row in history
        if all(row[k].casefold() == entry[k].casefold() for k in ("table", "event", "scope"))
        and any(row[k] != entry[k] for k in ("visibility", "fields", "mapping"))
    ]
