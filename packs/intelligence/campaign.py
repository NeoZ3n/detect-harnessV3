"""Index supplied, dated sources and retain provenance for each distinct event."""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime
from typing import Literal

from pydantic import Field, model_validator

from .reports import CVE, StrictModel

SOURCES = (
    "Local reports",
    "NVD",
    "CISA KEV",
    "Vendor research",
    "SigmaHQ",
    "Web search",
    "Code search",
    "Analyst notes",
)
Source = Literal[
    "NVD", "CISA KEV", "Vendor research", "SigmaHQ", "Web search", "Code search", "Analyst notes"
]


class Snapshot(StrictModel):
    source: Source
    name: str = Field(min_length=1, max_length=180)
    text: str = Field(default="", max_length=4_500_000)
    failed: bool = False


class Search(StrictModel):
    query: str = Field(min_length=2, max_length=200)
    start: str = Field(pattern=r"^\d{4}-\d\d-\d\d$")
    end: str = Field(pattern=r"^\d{4}-\d\d-\d\d$")
    reports: bool = True
    sources: list[Snapshot] = Field(max_length=20)

    @model_validator(mode="after")
    def dates(self):
        if date.fromisoformat(self.start) > date.fromisoformat(self.end):
            raise ValueError("Start date must precede end date.")
        return self


def normalized(value: str):
    return " ".join(value.casefold().split())


def date_of(text: str):
    for pattern, fmt in [
        (r"\b\d{4}[-/]\d{2}[-/]\d{2}(?=[^0-9]|$)", "%Y-%m-%d"),
        (r"\b[A-Z][a-z]{2,8} \d{1,2}, \d{4}\b", "%B %d, %Y"),
        (r"\b[A-Z][a-z]{2} \d{1,2}, \d{4}\b", "%b %d, %Y"),
    ]:
        if m := re.search(pattern, text):
            try:
                return datetime.strptime(m[0].replace("/", "-"), fmt).date().isoformat()
            except ValueError:
                continue
    return ""


def classify(source: str):
    return {
        "NVD": "Disclosure",
        "CISA KEV": "Catalog addition",
        "SigmaHQ": "Rule publication",
        "Vendor research": "Publication",
        "Analyst notes": "Analyst note",
        "Code search": "Code reference",
    }.get(source, "Report reference")


def first(d, *keys):
    return next((d[k] for k in keys if isinstance(d.get(k), str) and d[k].strip()), "")


def parse_record(row: dict, source: str):
    if isinstance(row.get("cve"), dict):
        row = row["cve"]
    cve = first(row, "cveID", "id", "cve", "CVE")
    when = first(
        row, "dateAdded", "published", "date", "published_at", "Date", "timestamp", "created"
    )
    label = first(row, "vulnerabilityName", "title", "name", "Title", "event", "summary")
    body = first(
        row, "description", "shortDescription", "text", "passage", "note", "message", "snippet"
    )
    if isinstance(row.get("descriptions"), list):
        body = next(
            (
                first(desc, "value")
                for desc in row["descriptions"]
                if isinstance(desc, dict) and desc.get("lang") == "en"
            ),
            body,
        )
    source_ref = first(row, "url", "link", "source", "reference", "Source")
    if not source_ref and CVE.fullmatch(cve):
        if source == "NVD":
            source_ref = "https://nvd.nist.gov/vuln/detail/" + cve.upper()
        elif source == "CISA KEV":
            source_ref = "https://www.cisa.gov/known-exploited-vulnerabilities-catalog"
    text = " ".join(part.strip() for part in [cve, label, body] if part.strip())
    return when, text, source_ref


def entries(snap: Snapshot):
    raw = snap.text
    if raw.startswith(("[", "{")):
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            rows = next(
                (
                    parsed[k]
                    for k in ("vulnerabilities", "records", "results", "items", "data", "events")
                    if isinstance(parsed.get(k), list)
                ),
                [parsed],
            )
        else:
            rows = parsed
        for i, row in enumerate(rows, 1):
            if not isinstance(row, dict):
                raise ValueError
            when, body, link = parse_record(row, snap.source)
            yield when, body, link or f"Entry {i}"
        return
    lines = raw.splitlines()
    if lines and re.search(r'(^|,)"?(date|dateAdded|published|timestamp)"?\s*,', lines[0], re.I):
        for i, row in enumerate(csv.DictReader(io.StringIO(raw)), 2):
            when, body, link = parse_record(row, snap.source)
            yield when, body, link or f"Row {i}"
        return
    if snap.source == "SigmaHQ" and re.search(r"^title\s*:", raw, re.M):
        for i, rule in enumerate(re.split(r"^---\s*$", raw, flags=re.M), 1):
            if not rule.strip():
                continue
            published = re.search(r"^date\s*:\s*(.+)", rule, re.M)
            yield published[1] if published else "", rule, f"Rule {i}"
        return
    for i, line in enumerate(lines, 1):
        if line.strip():
            yield line, line, f"Line {i}"


def timeline(ctx, req: Search):
    found = {}
    query = normalized(req.query)
    exact = CVE.fullmatch(query)
    status = []
    truncated = False

    def ingest(source, name, records, failed=False):
        nonlocal truncated
        audit = dict(
            source=source, name=name, scanned=0, matched=0, undated=0, outside=0, state="Searched"
        )
        status.append(audit)
        if failed:
            audit["state"] = "Unavailable"
            return
        try:
            for when, text, loc in records:
                if audit["scanned"] >= 30_000:
                    audit["state"] = "Partial · record limit"
                    break
                audit["scanned"] += 1
                line = " ".join(text.split())
                if exact:
                    if query not in [m.casefold() for m in CVE.findall(line)]:
                        continue
                elif query not in normalized(line):
                    continue
                day = date_of(when)
                if not day:
                    audit["undated"] += 1
                    continue
                if not req.start <= day <= req.end:
                    audit["outside"] += 1
                    continue
                audit["matched"] += 1
                kind = classify(source)
                # A CVE listing and a later catalog update are different evidence classes.
                key = (
                    day,
                    kind,
                    query
                    if exact and source in ("CISA KEV", "NVD")
                    else normalized(re.sub(r"^\d{4}[-/]\d{2}[-/]\d{2}\s*[-|•:]?", "", line)),
                )
                if len(found) >= 500 and key not in found:
                    truncated = True
                    continue
                at = line.casefold().find(query)
                snippet = line[max(0, at - 95) :][:400]
                result = found.setdefault(
                    key, {"day": day, "kind": kind, "text": snippet, "references": [], "count": 0}
                )
                result["count"] += 1
                ref = {"source": source, "name": name, "locator": loc[:260]}
                if ref not in result["references"] and len(result["references"]) < 4:
                    result["references"].append(ref)
        except (ValueError, OverflowError, csv.Error, RecursionError):
            audit["state"] = "Partial · malformed data" if audit["scanned"] else "Read failed"
        if not audit["scanned"] and audit["state"] == "Searched":
            audit["state"] = "No records"

    if req.reports:
        for item in ctx.list("intel.report"):
            d = item["data"]
            ingest(
                "Local reports",
                item["title"],
                (
                    (p["quote"], p["quote"], f"{p['id']} · revision {item['rev']}")
                    for p in d["passages"]
                ),
            )
    for s in req.sources:
        ingest(s.source, s.name, entries(s), s.failed)
    omitted = [name for name in SOURCES if not any(a["source"] == name for a in status)]
    return dict(
        query=req.query,
        start=req.start,
        end=req.end,
        truncated=truncated,
        events=sorted(found.values(), key=lambda e: (e["day"], e["kind"])),
        status=status[:150],
        status_truncated=len(status) > 150,
        omitted=omitted,
    )
