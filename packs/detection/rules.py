"""Compile Sigma locally. The fixture interpreter accepts a strict KQL filter subset."""

import json
import re
from copy import deepcopy
from uuid import NAMESPACE_URL, uuid5

import yaml
from sigma.backends.kusto import KustoBackend
from sigma.collection import SigmaCollection
from sigma.rule import SigmaRule

from core.registry import parse

from .catalog import EVENT_FIELD, TGS_GATE, table

LEVELS = ("informational", "low", "medium", "high", "critical")
OPERATORS = {"contains", "startswith", "endswith"}
IDENTIFIERS = {
    "FileName",
    "FolderPath",
    "ProcessCommandLine",
    "CommandLine",
    "InitiatingProcessFileName",
    "InitiatingProcessCommandLine",
    "NewProcessName",
    "SHA1",
    "SHA256",
    "RemoteIP",
    "IPAddress",
    "IpAddress",
    "RemoteUrl",
    "Computer",
    "DeviceName",
    "DeviceId",
    "AccountName",
    "UserPrincipalName",
}


def normalize_filters(raw, source):
    if not isinstance(raw, dict) or not 1 <= len(raw) <= 12:
        raise ValueError("Supply 1–12 field conditions as a JSON object.")
    filters = {}
    for key, value in raw.items():
        if not isinstance(key, str):
            raise ValueError("Use field names as condition keys.")
        field, sep, modifier = key.partition("|")
        field = source["sigma"].get(field, field)
        dtype = source["fields"].get(field)
        if not dtype:
            raise ValueError(
                "A field is absent from the target table. Check its spelling and mapping."
            )
        if sep and (modifier not in OPERATORS or dtype != "string"):
            raise ValueError("Only string fields support contains, startswith or endswith.")
        if dtype in ("int", "long"):
            if type(value) is not int or not 0 <= value <= 2147483647:
                raise ValueError("Numeric fields require a non-negative integer.")
        elif dtype != "string" or not isinstance(value, str) or not 0 < len(value.strip()) <= 180:
            raise ValueError("Use literal string or integer fields from the catalog.")
        elif any(c in value for c in "*?\n\r\t|;") or not value.isprintable():
            raise ValueError("Use plain values and explicit string modifiers instead of wildcards.")
        name = field + sep + modifier
        if name in filters:
            raise ValueError("Two conditions map to the same target field.")
        filters[name] = value
    return filters


def build_sigma(signal, title, severity, filters, description):
    source = table(signal["table"])
    values = normalize_filters(filters, source)
    discriminator = EVENT_FIELD.get(source["name"], "ActionType")
    if values.get(discriminator) != signal["filters"][discriminator]:
        raise ValueError("Keep the selected event discriminator or create a new map.")
    if severity not in LEVELS:
        raise ValueError("Select a valid severity.")
    logsource = {"product": "azure" if source["name"] in ("AuditLogs", "SigninLogs") else "windows"}
    logsource.update({k: source[k] for k in ("service", "category") if source[k]})
    identity = json.dumps([title, source["name"], values], sort_keys=True)
    rule = dict(
        title=title,
        id=str(uuid5(NAMESPACE_URL, "deforge/" + identity)),
        status="experimental",
        description=description,
        references=[source["reference"]],
        logsource=logsource,
        detection={"selection": values, "condition": "selection"},
        falsepositives=[signal["noise"]],
        level=severity,
    )
    return yaml.safe_dump(rule, allow_unicode=True, sort_keys=False, width=110)


def convert(raw, source):
    """Bind the selected table explicitly. The backend supplies the KQL predicate."""
    rule = deepcopy(raw)
    detection = rule.get("detection")
    if not isinstance(detection, dict) or len(detection) != 2:
        raise ValueError("This converter supports one named selection with a field map.")
    condition = detection.get("condition")
    if not isinstance(condition, str) or not re.fullmatch(r"[a-zA-Z_]\w{0,63}", condition):
        raise ValueError("Use a named selection as the Sigma condition.")
    selection = normalize_filters(detection.get(condition), source)
    detection[condition] = selection
    try:
        collection = SigmaCollection([SigmaRule.from_dict(rule)])
        queries = KustoBackend().convert(collection)
        if len(queries) != 1 or not isinstance(queries[0], str) or not queries[0].strip():
            raise ValueError
    except Exception:
        raise ValueError(
            "pySigma could not validate or convert that rule. Check its metadata and selection."
        ) from None
    return source["name"] + "\n| where " + queries[0].strip(), selection


_CLAUSE = re.compile(
    r"\s*([A-Za-z][A-Za-z0-9_]*)\s*(==|=~|contains|startswith|endswith)\s*"
    r"""("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\d+)\s*""",
    re.I,
)


def parse_kql(text, source):
    """Read literals, never execute input. Reject unsupported expressions before scoring."""
    match = re.fullmatch(r"\s*([A-Za-z]\w*)\s*\|\s*where\s+(.+?)\s*", text, re.I | re.S)
    if not match or match[1] != source["name"]:
        raise ValueError("Use the selected table followed by a where expression.")
    rest = match[2]
    if rest.startswith("(") and rest.endswith(")"):
        rest = rest[1:-1].strip()
    conditions = []
    while True:
        part = _CLAUSE.match(rest)
        if not part or len(conditions) == 12:
            raise ValueError(
                "Fixture scoring supports up to twelve literal comparisons joined by and."
            )
        field, op, literal = part.groups()
        op = op.lower()
        if literal.startswith("'"):
            if "\\" in literal:
                raise ValueError(
                    "Use double quotes and JSON escapes for strings containing backslashes."
                )
            value = literal[1:-1]
        else:
            try:
                value = json.loads(literal)
            except ValueError:
                raise ValueError("A KQL literal is malformed.") from None
        dtype = source["fields"].get(field)
        if dtype is None:
            raise ValueError("Unknown target column. Review the schema before evaluation.")
        if (
            (dtype in ("int", "long") and (type(value) is not int or op != "=="))
            or (dtype == "string" and not isinstance(value, str))
            or dtype not in ("int", "long", "string")
        ):
            raise ValueError("The field and literal have incompatible KQL types.")
        conditions.append((field, op, value))
        rest = rest[part.end() :]
        if not rest:
            return conditions
        join = re.match(r"(?:and\s+|\|\s*where\s+)", rest, re.I)
        if not join:
            raise ValueError("Use direct equality, contains, startswith or endswith joined by and.")
        rest = rest[join.end() :]


def parse_rule(kind, text, source):
    if kind == "kql":
        return text, {}, {}
    if kind != "sigma":
        raise ValueError("Choose Sigma or KQL.")
    try:
        # Keep common Sigma metadata dates as ISO strings. The shared reader
        # intentionally rejects YAML-native datetime objects.
        normalized = re.sub(
            r"(?m)^(date|modified):[ \t]+(\d{4}-\d{2}-\d{2})(?=[ \t]*(?:#.*)?\r?$)",
            r'\1: "\2"',
            text,
        )
        raw = parse(normalized.encode())
    except (TypeError, ValueError, RecursionError):
        raise ValueError(
            "Provide one valid UTF-8 Sigma document without aliases or duplicate keys."
        ) from None
    if not isinstance(raw, dict) or not isinstance(raw.get("logsource"), dict):
        raise ValueError("Supply Sigma YAML with a logsource and detection.")
    kql, selection = convert(raw, source)
    return kql, raw, selection


def clean_fixtures(rows, source):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 120:
        raise ValueError("Supply 1–120 labelled rows.")
    result = []
    for f in rows:
        if not isinstance(f, dict) or f.get("kind") not in ("positive", "variant", "benign"):
            raise ValueError("Each fixture needs a positive, variant or benign kind.")
        if f.get("provenance") not in ("synthetic", "observed", "public"):
            raise ValueError("Specify synthetic, observed or public provenance for every row.")
        row = f.get("row")
        if not isinstance(row, dict) or not row or row.keys() - source["fields"].keys():
            raise ValueError("Use only catalog columns for each fixture row.")
        for name, value in row.items():
            kind = source["fields"][name]
            if (kind in ("int", "long") and type(value) is not int) or (
                kind not in ("int", "long") and (not isinstance(value, str) or len(value) > 400)
            ):
                raise ValueError("A fixture field has the wrong data type or is too long.")
        result.append(dict(kind=f["kind"], provenance=f["provenance"], row=row))
    if len(json.dumps(result)) > 160000:
        raise ValueError("Limit the combined fixture payload to 160 KB.")
    return result


def _matches(row, clause):
    key, op, value = clause
    if key not in row:
        return False
    if op == "==":
        return row[key] == value
    left, right = row[key].lower(), value.lower()
    return {
        "=~": left == right,
        "contains": right in left,
        "startswith": left.startswith(right),
        "endswith": left.endswith(right),
    }[op]


def score(clauses, rows):
    results = []
    for i, case in enumerate(rows):
        missing = [k for k, _, _ in clauses if k not in case["row"]]
        actual = all(_matches(case["row"], clause) for clause in clauses)
        expected = case["kind"] != "benign"
        results.append(
            dict(
                index=i + 1,
                kind=case["kind"],
                provenance=case["provenance"],
                actual=actual,
                expected=expected,
                missing=missing,
                passed=not missing and actual == expected,
            )
        )
    return results


def review(kind, text, source, rows, *, named=False, held_out=False):
    """Analyze an independent submission or a generated rule with the same restrictions."""
    problems, warnings = [], []
    findings = dict(
        issues=problems,
        warnings=warnings,
        fields=[],
        results=[],
        kql="",
        label="signature",
        severity="unrated",
        evaluator="Local filter subset",
    )
    try:
        query, raw, _ = parse_rule(kind, text, source)
        findings["kql"] = query
        clauses = parse_kql(query, source)
    except ValueError as exc:
        problems.append(str(exc))
        return findings
    fields = sorted({c[0] for c in clauses})
    findings["fields"] = fields
    if source["name"] == "SecurityEvent" and ("EventID", "==", 4769) in clauses:
        if named or len(fields) == 1:
            problems.append(TGS_GATE)
            findings["label"] = "collection indicator"
        else:
            warnings.append(
                "Event 4769 is common in routine access. Validate the additional conditions independently."
            )
    if raw:
        log = raw["logsource"]
        if any(log.get(k) and source[k] and log[k] != source[k] for k in ("service", "category")):
            problems.append("The rule logsource conflicts with the selected table.")
        if raw.get("level") in LEVELS:
            findings["severity"] = raw["level"]
        if not raw.get("falsepositives"):
            warnings.append("Document likely legitimate activity.")
        if not raw.get("description"):
            warnings.append("Document the behaviour and triage objective.")
    if findings["severity"] == "unrated":
        warnings.append("Severity needs an analyst rating.")
    if any(k in IDENTIFIERS for k in fields):
        warnings.append("Check whether literal values unnecessarily limit coverage.")
    if len(fields) == 1:
        warnings.append("A single field can include routine events. Measure benign volume.")
    scores = score(clauses, rows)
    findings["results"] = scores
    if any(not s["passed"] for s in scores):
        problems.append(
            "A case failed or lacks a required column. Inspect its expected and observed result."
        )
    if {s["kind"] for s in scores} != {"positive", "variant", "benign"}:
        warnings.append("Add positive, variant and benign rows before claiming coverage.")
    elif (
        held_out
        and named
        and not problems
        and set(fields) - IDENTIFIERS - {EVENT_FIELD.get(source["name"], "ActionType")}
    ):
        findings["label"] = "behavioural"
    else:
        warnings.append(
            "Behavioural classification requires independent reserved cases and a behavioural predicate."
        )
    return findings
