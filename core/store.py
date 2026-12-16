"""Versioned local storage. No prompts, raw notes or response bodies in the ledger."""

import json
import os
import re
from hashlib import sha256
from pathlib import Path

import psycopg
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from psycopg.rows import dict_row


def canonical(value):
    # The bundled input types only use strings, small integers and ASCII field names.
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(value):
    return sha256(canonical(value)).hexdigest()


class Store:
    def __init__(self, url, key, schema="public"):
        if not re.fullmatch("[a-z][a-z0-9_]{0,62}", schema):
            raise ValueError("Bad schema name")
        self.url, self.schema = url, schema
        self.cipher = AESGCM(key)

    @classmethod
    def local(cls):
        from .local import database_url, encryption_key

        return cls(database_url(), encryption_key())

    def connect(self):
        return psycopg.connect(
            self.url,
            autocommit=True,
            row_factory=dict_row,
            connect_timeout=4,
            options=f"-c search_path={self.schema}",
        )

    def migrate(self):
        with self.connect() as db, db.transaction():
            db.execute("SELECT pg_advisory_xact_lock(1700401)")
            db.execute("CREATE TABLE IF NOT EXISTS schema_version (version int PRIMARY KEY)")
            row = db.execute("SELECT max(version) AS v FROM schema_version").fetchone()
            if row["v"] is None:
                db.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
                db.execute("INSERT INTO schema_version VALUES (1)")
            if row["v"] in (None, 1):
                db.execute(Path(__file__).with_name("settlements.sql").read_text(encoding="utf-8"))
                db.execute("INSERT INTO schema_version VALUES (2)")
            if row["v"] in (None, 1, 2):
                db.execute(Path(__file__).with_name("workspace.sql").read_text(encoding="utf-8"))
                db.execute("INSERT INTO schema_version VALUES (3)")
            elif row["v"] != 3:
                raise RuntimeError("Unsupported schema version")

    def save(self, db, rid, step, rev, value, now):
        checksum = digest(value)
        aad = canonical([rid, step.id, rev, step.output_type, checksum])
        nonce = os.urandom(12)
        blob = nonce + self.cipher.encrypt(nonce, canonical(value), aad)
        db.execute(
            "INSERT INTO artifacts VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (rid, step.id, rev, step.output_type, checksum, blob, now),
        )
        return checksum

    def read(self, db, rid, step, rev):
        row = db.execute(
            "SELECT * FROM artifacts WHERE run_id=%s AND step=%s AND revision=%s",
            (rid, step.id, rev),
        ).fetchone()
        if row is None:
            return None
        blob = row["ciphertext"]
        aad = canonical([rid, step.id, rev, step.output_type, row["sha256"]])
        try:
            return json.loads(self.cipher.decrypt(blob[:12], blob[12:], aad))
        except (ValueError, InvalidTag):
            raise ValueError("Artifact unavailable") from None
