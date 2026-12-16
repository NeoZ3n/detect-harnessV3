"""The trusted application composition root. No user-specified imports."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter

import httpx
from pydantic import ValidationError

from core import agent, connections, flows, modules
from core.runtime import Problem
from core.workspace import BUILTINS, Context, required_text
from packs import detection, intelligence

KEV = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
NVD = "https://services.nvd.nist.gov/rest/json/cves/2.0?cveId="
PERSONAL = {"workspace.memory", "workspace.chat", "artifact"}


def public_record(record):
    # Reserved inputs stay on the server after approval. A fixture download
    # is a separate, explicit export from the target page.
    if isinstance(record, dict) and record.get("kind") == "detection.map":
        return record | {"data": {k: v for k, v in record["data"].items() if k != "rows"}}
    return record


def _connections(ctx, op, d):
    if op != "feed":
        return connections.handle(ctx, op, d)
    if not ctx.enabled("campaign") or d.get("approved") is not True:
        raise Problem(403, "Approve this public source in the campaign tracker.")
    feed = d.get("feed")
    cve = required_text(d.get("cve"), 32).upper()
    if feed not in ("kev", "nvd") or not re.fullmatch(r"CVE-\d{4}-\d{4,18}", cve, re.ASCII):
        raise ValueError("Choose KEV or NVD and supply one complete CVE ID.")
    url = KEV if feed == "kev" else NVD + cve
    raw = bytearray()
    try:
        with (
            connections.public_feed(url),
            httpx.stream(
                "GET",
                url,
                headers={"Accept": "application/json", "Accept-Encoding": "identity"},
                follow_redirects=False,
                trust_env=False,
                timeout=20.0,
            ) as response,
        ):
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise Problem(
                    502, "This source returned an unsupported encoding. Import a local snapshot."
                )
            for chunk in response.iter_raw(65536):
                if len(raw) + len(chunk) > 16 * 1024**2:
                    raise Problem(413, "Source response exceeded 16 MiB.")
                raw.extend(chunk)
        result = json.loads(raw)
        if feed == "kev":
            result["vulnerabilities"] = [
                row for row in result["vulnerabilities"] if row.get("cveID") == cve
            ]
            result["count"] = len(result["vulnerabilities"])
        if not isinstance(result.get("vulnerabilities"), list):
            raise KeyError
        return {"text": json.dumps(result, ensure_ascii=False), "source": url}
    except (httpx.HTTPError, OSError, json.JSONDecodeError, KeyError, AttributeError, TypeError):
        raise Problem(
            502, "Unable to retrieve this source. You can still import a local snapshot."
        ) from None


def _search(ctx, d):
    # Private lexical retrieval over decrypted content. Never index credentials or tool grants.
    def terms(s):
        return re.findall(r"[\w.-]{2,}", s.casefold())

    query = set(terms(required_text(d.get("query"), 1500)))
    collection = []
    for kind in ("artifact", "detection.entry", "workspace.memory"):
        for item in ctx.list(kind):
            meta = item["data"]
            if (
                kind == "workspace.memory"
                and meta.get("scope") == "module"
                and meta.get("module") != d.get("module")
            ):
                continue
            if meta.get("extra", {}).get("approved") is False:
                continue
            text = meta.get("text") or json.dumps(meta, ensure_ascii=False)
            for i in range(0, min(65536, len(text)), 850):
                excerpt = text[max(0, i - 80) : i + 850]
                tokens = Counter(terms(item["title"] + " " + excerpt))
                collection.append((item, excerpt, tokens))
    freq = Counter(
        token for _, _, terms_in_doc in collection for token in query.intersection(terms_in_doc)
    )
    ranked = {}
    for item, excerpt, tokens in collection:
        score = sum(
            math.log(1 + (len(collection) - freq[w] + 0.5) / (freq[w] + 0.5))
            * tokens[w]
            * 2.2
            / (tokens[w] + 1.2 * (0.25 + 0.75 * sum(tokens.values()) / 120))
            for w in query.intersection(tokens)
        )
        if score > ranked.get(item["id"], {}).get("score", 0):
            ranked[item["id"]] = {
                "score": score,
                "excerpt": excerpt,
                **{k: item[k] for k in ("id", "rev", "title", "kind")},
            }
    return {"matches": sorted(ranked.values(), key=lambda m: -m["score"])[:10]}


def _existing(ctx, d, kinds):
    record = ctx.get(d.get("id"))
    if not record or record["kind"] not in kinds:
        raise Problem(404, "Record unavailable.")
    if d.get("rev") != record["rev"]:
        raise Problem(409, "The record changed. Refresh and try again.")
    return record


def _workspace(ctx, op, d):
    if op == "history":
        item = ctx.get(d.get("id"))
        if not item or item["kind"] not in PERSONAL:
            raise Problem(404, "This record is not in your library.")
        return {"versions": ctx.history(item["id"])}
    if op == "delete":
        item = _existing(ctx, d, PERSONAL)
        ctx.delete(item["id"], expected=item["rev"])
        return {"removed": True}
    if op == "toggle":
        page = required_text(d.get("page"), 100)
        enabled = d.get("enabled")
        if type(enabled) is not bool:
            raise Problem(422, "Choose on or off.")
        if page in BUILTINS:
            rid = "switch." + page
            current = ctx.get(rid)
            return ctx.save(
                "switch",
                page,
                dict(page=page, enabled=enabled),
                rid,
                expected=current["rev"] if current else 0,
            )
        prefix, _, rid = page.partition("/")
        m = ctx.get(rid)
        if (
            not m
            or m["kind"] != "module"
            or {"flow": "flow", "module": "skill"}.get(prefix) != m["data"].get("engine")
        ):
            raise Problem(404, "Select an installed module.")
        return ctx.save(
            "module", m["title"], m["data"] | {"enabled": enabled}, rid, expected=m["rev"]
        )
    if op == "artifact":
        typ = required_text(d.get("type"), 80)
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.@-]{0,79}", typ):
            raise ValueError("Invalid artifact type.")
        title = required_text(d.get("title"))
        text = required_text(d.get("text"), 1_800_000)
        source = required_text(d.get("source", "manual"), 200, blank=True)
        extra = {"manual": True}
        if d.get("id"):
            row = _existing(ctx, d, {"artifact"})
            if row["data"].get("extra", {}).get("approved") is False:
                raise Problem(409, "Review the pending item in its originating module first.")
            return ctx.save(
                "artifact",
                title,
                dict(type=typ, text=text, source="manual", extra=extra),
                row["id"],
                expected=row["rev"],
            )
        return ctx.artifact(typ, title, text, source=source, extra=extra)
    if op == "privacy":
        terms = d.get("terms")
        if not isinstance(terms, list) or len(terms) > 200:
            raise ValueError("Use up to 200 dictionary entries.")
        clean = list(dict.fromkeys(required_text(t, 120).strip() for t in terms))
        return ctx.save(
            "workspace.privacy",
            "Privacy dictionary",
            {"terms": clean},
            "workspace.privacy",
            expected=d.get("rev", 0),
        )
    if op == "mask":
        return {"text": ctx.mask(required_text(d.get("text"), 200000))}
    if op == "search":
        return _search(ctx, d)
    if op == "memory":
        scope = d.get("scope")
        if scope not in ("user", "project", "module") or d.get("approved") is not True:
            raise Problem(403, "Review this memory before saving.")
        area = required_text(d.get("module", "chat"), 100) if scope == "module" else ""
        current = _existing(ctx, d, {"workspace.memory"}) if d.get("id") else None
        return ctx.save(
            "workspace.memory",
            required_text(d.get("title")),
            {"text": ctx.mask(required_text(d.get("text"), 6000)), "scope": scope, "module": area},
            current["id"] if current else None,
            expected=current["rev"] if current else 0,
        )
    raise Problem(404, "Unknown workspace operation.")


HANDLERS = {
    "workspace": _workspace,
    "connections": _connections,
    "modules": modules.handle,
    "flows": flows.handle,
    "agent": agent.handle,
    "detection": detection.handle,
    "intel": intelligence.handle,
}


def context(runtime, session_id):
    return Context(runtime.store, HANDLERS, hashlib.sha256(session_id.encode()).hexdigest())


def command(ctx, operation, data, request_id):
    # A duplicate never reissues an external call. Recover from the authoritative
    # workspace view instead of caching prompts, credentials or ephemeral tickets.
    key = hashlib.sha256((ctx.session + ":" + request_id).encode()).hexdigest()
    with ctx.store.connect() as db, db.transaction():
        db.execute("DELETE FROM workspace_requests WHERE recorded < now() - interval '1 day'")
        if not db.execute(
            "INSERT INTO workspace_requests(request_hash) VALUES (%s) ON CONFLICT DO NOTHING",
            (key,),
        ).rowcount:
            raise Problem(409, "Request already submitted. Refresh to see its outcome.")
    try:
        return ctx.call(operation, data)
    except ValidationError:
        raise Problem(422, "Invalid field values. Check required fields and size limits.") from None
    except (
        json.JSONDecodeError,
        UnicodeError,
        RecursionError,
        TypeError,
        KeyError,
        IndexError,
        OverflowError,
    ):
        raise Problem(422, "The supplied data could not be processed. Check its format.") from None
    except ValueError as exc:
        message = str(exc)
        if not message or len(message) > 350 or "\n" in message:
            message = "A validation check failed. Check the input and selected module."
        raise Problem(422, message) from None
