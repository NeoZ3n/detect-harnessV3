"""One-time operator approval for a fixed, in-memory ADX datatable comparison."""

import json
import re
import secrets
import threading
import time
from collections import Counter
from hashlib import sha256

import httpx

from core import connections
from core.store import digest

from . import catalog, rules, targets

ENDPOINT = "http://127.0.0.1:8080/v2/rest/query"
_TTL = 300
_lock = threading.Lock()
_pending = {}
_UNSAFE = (
    "The package exceeds the safe emulator subset. Review the downloadable fixture file manually."
)
_INVALID = "The emulator returned incomplete or inconsistent results. No outcome was recorded."


def _safe_literal(value, dtype):
    if dtype in ("int", "long"):
        bits = 31 if dtype == "int" else 63
        if type(value) is int and -(2**bits) <= value < 2**bits:
            return
    # Reject quotes, escapes, control characters, statement delimiters and non-ASCII.
    if (
        dtype == "string"
        and isinstance(value, str)
        and re.fullmatch(r"[a-zA-Z0-9 _.:/@+-]{0,400}", value)
    ):
        return
    raise ValueError(_UNSAFE)


def _query(record, rows):
    # Never copy free-form source into a request. Rebuild from typed operators, table
    # metadata and literal values, then compare with the approved comparison list.
    data = record["data"]
    source = catalog.table(data["table"])
    cases = rules.clean_fixtures(rows, source)
    filters = rules.normalize_filters(data["filters"], source)
    clauses = []
    for key, value in filters.items():
        field, _, modifier = key.partition("|")
        dtype = source["fields"][field]
        _safe_literal(value, dtype)
        operator = modifier or ("=~" if dtype == "string" else "==")
        clauses.append((field, operator, value))
    if Counter(clauses) != Counter(rules.parse_kql(data["kql"], source)):
        raise ValueError(_UNSAFE)
    fields = sorted({c[0] for c in clauses})
    if fields != data["review"]["fields"] or any(
        not re.fullmatch("[A-Za-z][A-Za-z0-9_]*", k) for k in fields
    ):
        raise ValueError(_UNSAFE)
    for case in cases:
        for field in fields:
            _safe_literal(case["row"].get(field), source["fields"][field])
    predicate = " and ".join(f"{field} {op} {json.dumps(value)}" for field, op, value in clauses)
    # fixture_script renders only fixed column declarations and JSON-encoded literals.
    rebuilt = {**data, "kql": source["name"] + "\n| where " + predicate}
    query = targets.fixture_script(rebuilt, cases)
    if len(query.encode()) > 192_000:
        raise ValueError(_UNSAFE)
    return query


def preview(ctx, record, rows, database):
    if not isinstance(database, str) or not re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,63}", database):
        raise ValueError(
            "Provide an existing emulator database name using letters, digits and underscores."
        )
    query = _query(record, rows)
    token = secrets.token_urlsafe(32)
    metadata = {
        "endpoint": ENDPOINT,
        "database": database,
        "rule_id": record["id"],
        "revision": record["rev"],
        "digest": record["data"]["digest"],
        "fixtures_sha256": record["data"]["fixtures_sha256"],
        "query_sha256": sha256(query.encode()).hexdigest(),
        "count": len(rows),
    }
    with _lock:
        for key, (_, expiry, _) in list(_pending.items()):
            if expiry <= time.monotonic():
                del _pending[key]
        if len(_pending) >= 40:
            del _pending[next(iter(_pending))]
        _pending[token] = (ctx.session, time.monotonic() + _TTL, metadata)
    return {**metadata, "ticket": token, "query": query, "expires_in": _TTL}


def _post(database, query):
    raw = bytearray()
    deadline = time.monotonic() + 30
    try:
        with (
            connections.local_emulator(),
            httpx.stream(
                "POST",
                ENDPOINT,
                json={"db": database, "csl": query},
                headers={"Accept": "application/json", "Accept-Encoding": "identity"},
                timeout=httpx.Timeout(15, connect=3),
                follow_redirects=False,
                trust_env=False,
            ) as response,
        ):
            if response.status_code != 200:
                raise ValueError(
                    "The emulator rejected the request. Check the database and local ADX service."
                )
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise ValueError(_INVALID)
            for chunk in response.iter_raw():
                if time.monotonic() > deadline or len(raw) + len(chunk) > 512 * 1024:
                    raise ValueError("Emulator reply exceeded the local size or time limit.")
                raw.extend(chunk)
    except (httpx.HTTPError, OSError):
        raise ValueError(
            "Could not reach the ADX emulator on 127.0.0.1:8080. Check the local service."
        ) from None
    try:
        return json.loads(raw)
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError(_INVALID) from None


def _results(frames, rows):
    """Accept one complete, non-progressive V2 primary result with every row exactly once."""
    if not isinstance(frames, list) or not frames or not all(isinstance(f, dict) for f in frames):
        raise ValueError(_INVALID)
    completion = frames[-1]
    if (
        completion.get("FrameType") != "DataSetCompletion"
        or completion.get("HasErrors") is not False
        or completion.get("Cancelled") is not False
        or any(f.get("error") or f.get("Exceptions") or f.get("OneApiErrors") for f in frames)
    ):
        raise ValueError(_INVALID)
    primary = [
        f
        for f in frames
        if f.get("FrameType") == "DataTable" and f.get("TableKind") == "PrimaryResult"
    ]
    if len(primary) != 1:
        raise ValueError(_INVALID)
    columns = primary[0].get("Columns")
    result = primary[0].get("Rows")
    if (
        not isinstance(columns, list)
        or not all(isinstance(col, dict) for col in columns)
        or [col.get("ColumnName") for col in columns]
        != ["CaseId", "Kind", "Expected", "Matched", "Passed"]
        or not isinstance(result, list)
        or len(result) != len(rows)
    ):
        raise ValueError(_INVALID)
    outcomes = []
    for index, (line, fixture) in enumerate(zip(result, rows, strict=True), 1):
        expected = fixture["kind"] != "benign"
        if (
            not isinstance(line, list)
            or len(line) != 5
            or type(line[0]) is not int
            or line[0] != index
            or line[1] != fixture["kind"]
            or line[2] is not expected
            or type(line[3]) is not bool
            or line[4] is not (expected == line[3])
        ):
            raise ValueError(_INVALID)
        outcomes.append(
            dict(
                index=index,
                kind=fixture["kind"],
                provenance=fixture["provenance"],
                expected=expected,
                actual=line[3],
                passed=expected == line[3],
            )
        )
    return outcomes


def run(ctx, ticket, verify):
    if not isinstance(ticket, str) or len(ticket) > 100:
        raise ValueError("Preview the emulator query before approving it.")
    with _lock:
        pending = _pending.pop(ticket, None)
    if not pending or pending[0] != ctx.session or pending[1] <= time.monotonic():
        raise ValueError("Preview expired or already used. Review a new preview.")
    meta = pending[2]
    ref = {"id": meta["rule_id"], "rev": meta["revision"], "digest": meta["digest"]}
    record, rows = verify(ctx, ref)
    query = _query(record, rows)
    if (
        sha256(query.encode()).hexdigest() != meta["query_sha256"]
        or digest(rows) != meta["fixtures_sha256"]
    ):
        raise ValueError("The approved query or case set changed. Request a new preview.")
    outcomes = _results(_post(meta["database"], query), rows)
    # Never attach a reply to a revised rule or to superseded collection evidence.
    verify(ctx, ref)
    return ctx.save(
        "detection.emulator",
        record["title"],
        {**meta, "results": outcomes, "passed": all(r["passed"] for r in outcomes)},
    )
