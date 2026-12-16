"""Encrypted project data and the capability boundary for trusted pack handlers."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from cryptography.exceptions import InvalidTag

from .privacy import redact
from .runtime import Problem
from .store import Store, canonical

BUILTINS = frozenset(
    (
        "hypothesis",
        "review",
        "knowledge",
        "targets",
        "reports",
        "scenario",
        "campaign",
        "strategy",
        "regex",
        "anonymizer",
        "demo",
    )
)
SYSTEM = frozenset(
    (
        "connections",
        "modules",
        "builder",
        "chat",
        "agent",
        "settings",
        "runs",
        "artifacts",
        "home",
        "import",
    )
)
ENGINE = {"modules": "skill", "flows": "flow"}
NESTED = {
    "connections.preview",
    "modules.prepare",
    "modules.regex",
    "modules.mask",
    "workspace.mask",
}
Record = dict[str, Any]


def required_text(value, limit=180, *, blank=False):
    if (
        not isinstance(value, str)
        or len(value) > limit
        or "\x00" in value
        or (not blank and not value.strip())
    ):
        raise Problem(422, f"Expected text up to {limit:,} characters.")
    return value


def _key(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_.:@/-]{1,160}", value):
        raise Problem(422, "Invalid record identifier.")
    return value


class Context:
    def __init__(self, store: Store, handlers: dict, session: str, area="workspace", depth=0):
        self.store = store
        self.handlers = handlers
        self.area = area
        self.session = session
        self.depth = depth

    def call(self, operation: str, data: dict):
        area, sep, op = operation.partition(".")
        if not sep or area not in self.handlers or not isinstance(data, dict):
            raise Problem(404, "Unknown workspace operation.")
        agent_action = (
            self.depth == 1
            and self.area == "agent"
            and operation in {"connections.send", "connections.discard", "workspace.search"}
        )
        if self.depth > 2 or (self.depth and operation not in NESTED and not agent_action):
            raise Problem(403, "This action needs a separate operator request.")
        child = Context(self.store, self.handlers, self.session, area, self.depth + 1)
        return self.handlers[area](child, op, data)

    def _authorize(self, kind, content):
        if kind == "artifact":
            return
        if self.area == "workspace" and (
            kind in {"module", "switch"} or kind.startswith("workspace.")
        ):
            return
        if kind == "module" and self.area in ENGINE and content.get("engine") == ENGINE[self.area]:
            return
        if kind.startswith(self.area + "."):
            return
        raise Problem(403, "The module cannot modify this record.")

    def _read(self, row) -> Record:
        blob = row["encrypted"]
        identity = [row["id"], row["kind"], row["rev"]]
        try:
            content = json.loads(
                self.store.cipher.decrypt(blob[:12], blob[12:], canonical(identity))
            )
        except (InvalidTag, ValueError):
            raise Problem(
                409, "A saved record could not be authenticated. Check the local key."
            ) from None
        return {
            "id": row["id"],
            "kind": row["kind"],
            "rev": row["rev"],
            "updated": row["updated"].isoformat(),
            **content,
        }

    def list(self, kind: str | None = None) -> list[Record]:
        q = "SELECT DISTINCT ON(id) * FROM workspace_versions "
        params = ()
        if kind:
            q += "WHERE kind=%s "
            params = (_key(kind),)
        q = "SELECT * FROM (" + q + "ORDER BY id, rev DESC) latest ORDER BY updated DESC"
        with self.store.connect() as db:
            return [self._read(row) for row in db.execute(q, params)]

    def get(self, id: str) -> Record | None:
        if not id:
            return None
        with self.store.connect() as db:
            row = db.execute(
                "SELECT * FROM workspace_versions WHERE id=%s ORDER BY rev DESC LIMIT 1",
                (_key(id),),
            ).fetchone()
            return self._read(row) if row else None

    def history(self, id: str) -> list[Record]:
        with self.store.connect() as db:
            return [
                self._read(r)
                for r in db.execute(
                    "SELECT * FROM workspace_versions WHERE id=%s ORDER BY rev DESC", (_key(id),)
                )
            ]

    def save(
        self,
        kind: str,
        title: str,
        data: dict,
        id: str | None = None,
        *,
        expected: int | None = None,
    ) -> Record:
        kind = _key(kind)
        if not isinstance(data, dict):
            raise Problem(422, "Record data must be an object.")
        self._authorize(kind, data)
        title = required_text(title, 320).strip()
        raw = canonical({"title": title, "data": data})
        if len(raw) > 2 * 1024 * 1024:
            raise Problem(413, "This record exceeds 2 MiB. Split it into smaller entries.")
        rid = _key(id or str(uuid4()))
        with self.store.connect() as db, db.transaction():
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 49))", (rid,))
            row = db.execute(
                "SELECT * FROM workspace_versions WHERE id=%s ORDER BY rev DESC LIMIT 1", (rid,)
            ).fetchone()
            rev = row["rev"] if row else 0
            if expected is not None and (type(expected) is not int or expected != rev):
                raise Problem(409, "The record changed. Refresh before saving another version.")
            if row:
                if row["kind"] != kind:
                    raise Problem(409, "Cannot replace a different kind of record.")
                self._authorize(kind, self._read(row)["data"])
            rev += 1
            nonce = os.urandom(12)
            blob = nonce + self.store.cipher.encrypt(nonce, raw, canonical([rid, kind, rev]))
            now = datetime.now(UTC)
            db.execute(
                "INSERT INTO workspace_versions (id,rev,kind,updated,encrypted) VALUES (%s,%s,%s,%s,%s)",
                (rid, rev, kind, now, blob),
            )
        return dict(id=rid, kind=kind, rev=rev, updated=now.isoformat(), title=title, data=data)

    def delete(self, id: str, *, expected: int | None = None):
        rid = _key(id)
        with self.store.connect() as db, db.transaction():
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 49))", (rid,))
            row = db.execute(
                "SELECT * FROM workspace_versions WHERE id=%s ORDER BY rev DESC LIMIT 1", (rid,)
            ).fetchone()
            if not row:
                raise Problem(404, "Record not found.")
            self._authorize(row["kind"], self._read(row)["data"])
            if expected is not None and row["rev"] != expected:
                raise Problem(409, "The record changed. Refresh before deleting it.")
            db.execute("DELETE FROM workspace_versions WHERE id=%s", (rid,))

    def artifact(
        self, type: str, title: str, text: str, *, source: str = "", extra: dict | None = None
    ):
        return self.save(
            "artifact",
            title,
            {
                "type": required_text(type, 80),
                "source": required_text(source, 200, blank=True),
                "text": required_text(text, 1_800_000, blank=True),
                "extra": extra or {},
            },
        )

    def enabled(self, page: str) -> bool:
        if page in SYSTEM:
            return True
        if page in BUILTINS:
            switch = self.get("switch." + page)
            return not switch or switch["data"].get("enabled") is True
        group, _, rid = page.partition("/")
        if group not in ("module", "flow") or not rid:
            return False
        item = self.get(rid)
        return bool(
            item
            and item["kind"] == "module"
            and item["data"].get("engine") == ("flow" if group == "flow" else "skill")
            and item["data"].get("enabled") is True
        )

    def mask(self, text: str) -> str:
        options = self.get("workspace.privacy")
        terms = options["data"].get("terms", []) if options else []
        salt = hmac.digest(self.session.encode(), b"workspace masking", hashlib.sha256)
        return redact(text, terms, salt)
