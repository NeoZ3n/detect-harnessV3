"""Extract source-linked defensive observations locally. Source prose has no tool access."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Document(StrictModel):
    title: str = Field(min_length=1, max_length=160)
    text: str = Field(default="", max_length=320_000)
    pdf: str = Field(default="", max_length=7_000_000)
    html: bool = False
    source: str = Field(default="", max_length=300)


class PageText(HTMLParser):
    hidden = {
        "style",
        "script",
        "object",
        "iframe",
        "noscript",
        "template",
        "svg",
        "head",
        "canvas",
    }
    breaks = {
        "br",
        "div",
        "p",
        "h1",
        "h2",
        "h3",
        "h4",
        "li",
        "td",
        "section",
        "tr",
        "article",
        "blockquote",
    }

    def __init__(self):
        super().__init__()
        self.depth = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.hidden:
            self.depth += 1
        elif tag in self.breaks:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.hidden:
            self.depth = max(0, self.depth - 1)
        elif tag in self.breaks:
            self.parts.append("\n")

    def handle_data(self, text):
        if not self.depth:
            self.parts.append(text)


def document_pages(doc: Document):
    if bool(doc.pdf) == bool(doc.text):
        raise ValueError("Choose one document or paste a report.")
    if doc.pdf:
        try:
            raw = base64.b64decode(doc.pdf, validate=True)
            if not raw.startswith(b"%PDF-") or len(raw) > 5 * 1024**2:
                raise ValueError
            result = subprocess.run(
                [sys.executable, "-I", "-B", str(Path(__file__).with_name("pdf_reader.py"))],
                input=raw,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env={
                    k: os.environ[k]
                    for k in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG")
                    if k in os.environ
                },
                timeout=18,
                check=True,
            )
            return json.loads(result.stdout), hashlib.sha256(raw).hexdigest()
        except (ValueError, binascii.Error, subprocess.SubprocessError, OSError):
            raise ValueError(
                "Could not read this PDF. Choose an unencrypted text PDF under 5 MiB, 120 pages and 320,000 characters."
            ) from None
    text = doc.text
    if doc.html:
        parser = PageText()
        parser.feed(text)
        parser.close()
        text = "".join(parser.parts)
    return [text], hashlib.sha256(doc.text.encode()).hexdigest()


# Patterns are analyst prompts. Only identifiers written in the source count as explicit.
TECHNIQUE = re.compile(r"\bT\d{4}(?:\.\d{3})?\b", re.I)
CVE = re.compile(r"\bCVE-\d{4}-\d{4,8}\b", re.I)
PROFILES = [
    (
        r"\b(?:phishing|phish|spearphishing|malicious attachment)\b",
        "Suspicious message",
        "T1566",
        "Review mail delivery, URLs and attachment verdicts.",
    ),
    (
        r"\b(?:suspicious (?:sign.in|login)|valid accounts?|compromised (?:identity|accounts?)|unauthori[sz]ed login)\b",
        "Anomalous account use",
        "T1078",
        "Compare sign-in context and session risk with the user's baseline.",
    ),
    (
        r"\b(?:password spray(?:ing)?|brute force|repeated failed (?:logins|sign.ins))\b",
        "Authentication failures",
        "T1110",
        "Check account fan-out and successful follow-up sign-ins.",
    ),
    (
        r"\b(?:powershell|pwsh)\b",
        "Script interpreter activity",
        "T1059.001",
        "Review parent process and script provenance.",
    ),
    (
        r"\b(?:shell command|cmd\.exe|command interpreter|shell script)\b",
        "Command interpreter activity",
        "T1059",
        "Correlate process origins with approved administration.",
    ),
    (
        r"\b(?:kerberoasting|kerberos service ticket)\b",
        "Service ticket activity",
        "T1558.003",
        "Check collection and service account baselines on domain controllers.",
    ),
    (
        r"\b(?:scheduled task|cron job)\b",
        "Scheduled activity",
        "T1053",
        "Identify the creator, affected endpoint and expected maintenance window.",
    ),
    (
        r"\b(?:account creation|new (?:cloud |user )?account|created (?:an? )?account)\b",
        "Account creation",
        "T1136",
        "Compare account creation with authorized provisioning records.",
    ),
    (
        r"\b(?:role assignment|privilege change|account manipulation|group membership)\b",
        "Access change",
        "T1098",
        "Correlate changes to privileges with the approval history.",
    ),
    (
        r"\b(?:logging disabled|disabled logging|tampering|defen[sc]e impairment)\b",
        "Telemetry integrity",
        "T1562",
        "Check audit policy, agent health and gaps in collection.",
    ),
    (
        r"\b(?:data encrypted for impact|ransomware|mass file encryption)\b",
        "File availability risk",
        "T1486",
        "Inspect file activity rates and recovery readiness.",
    ),
    (
        r"\b(?:cloud storage access|access to cloud storage)\b",
        "Cloud data access",
        "T1530",
        "Confirm object access events include identity, operation and resource.",
    ),
    (
        r"\b(?:remote desktop|rdp|remote services)\b",
        "Remote access",
        "T1021",
        "Compare session and endpoint records with normal access paths.",
    ),
]
SIGNALS = [
    (re.compile(pattern, re.I), title, technique, question)
    for pattern, title, technique, question in PROFILES
]
EXTRA = re.compile(
    r"\b(?:alert|suspicious|unusual|unauthori[sz]ed|compromise|detected|malicious|telemetry|anomal(?:ous|y)|observed|investigation|audit logs?)\b",
    re.I,
)
COMMAND = re.compile(
    r"\b(?:process command line|command.line|command invocation|cmd\.exe|pwsh|powershell|script interpreter|shell command)\b",
    re.I,
)


def read_report(doc: Document):
    pages, fp = document_pages(doc)
    if not any(page.strip() for page in pages):
        raise ValueError("No readable text found. Use a text export or run OCR locally first.")
    hits = []
    other = []
    found = 0
    for page_no, page in enumerate(pages, 1):
        page = page.replace("\x00", "")
        for paragraph in re.finditer(r"[^\r\n]+", page):
            # Bound long unbroken lines without inventing source text.
            for part in re.finditer(r".{1,580}(?:\s+|$)|.{1,580}", paragraph.group()):
                passage = part.group().strip()
                if len(passage) < 4:
                    continue
                offset = (
                    paragraph.start()
                    + part.start()
                    + len(part.group())
                    - len(part.group().lstrip())
                )
                explicit = list(dict.fromkeys(t.upper() for t in TECHNIQUE.findall(passage)))[:10]
                cves = list(dict.fromkeys(v.upper() for v in CVE.findall(passage)))[:10]
                matched = [s for s in SIGNALS if s[0].search(passage)]
                candidate = list(dict.fromkeys(p[2] for p in matched if p[2] not in explicit))
                label = (
                    matched[0][1]
                    if matched
                    else "Technique reference"
                    if explicit
                    else "Advisory reference"
                    if cves
                    else "Reported observation"
                )
                event = {
                    "id": f"p{page_no}-{offset}",
                    "page": page_no,
                    "start": offset,
                    "end": offset + len(passage),
                    "quote": passage,
                    "label": label,
                    "explicit": explicit,
                    "inferred": candidate,
                    "cves": cves,
                    "command": bool(COMMAND.search(passage)),
                    "check": matched[0][3]
                    if matched
                    else "Confirm the observation, evidence source and collection scope.",
                }
                if matched or explicit or cves or EXTRA.search(passage):
                    found += 1
                    if len(hits) < 120:
                        hits.append(event)
                elif len(other) < 16:
                    other.append(event)
    if not hits and not other:
        raise ValueError("No readable passages. Paste a longer excerpt.")
    return {
        "title": doc.title,
        "source": doc.source,
        "sha256": fp,
        "pages": len(pages),
        "hits": found,
        "passages": hits or other,
        "is_pdf": bool(doc.pdf),
        "characters": sum(len(p) for p in pages),
    }
