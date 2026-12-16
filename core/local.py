"""Prepare one private, local PostgreSQL database for the offline workspace."""

from __future__ import annotations

import os
import secrets
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from psycopg import Error
from psycopg.conninfo import conninfo_to_dict

ROOT = Path(__file__).resolve().parents[1]


def _state() -> Path:
    return Path(os.environ.get("DEFORGE_STATE_DIR", ROOT / ".state")).resolve()


def _dpapi(value: bytes, *, protect: bool) -> bytes:
    """Use current-user DPAPI without opening any prompts."""
    if os.name != "nt":
        return value
    import ctypes as ct
    from ctypes import wintypes as wt

    class Blob(ct.Structure):
        _fields_ = [("size", wt.DWORD), ("data", ct.c_void_p)]

    lib = ct.WinDLL("crypt32", use_last_error=True)
    transform = lib.CryptProtectData if protect else lib.CryptUnprotectData
    transform.argtypes = [
        ct.POINTER(Blob),
        ct.c_void_p,
        ct.c_void_p,
        ct.c_void_p,
        ct.c_void_p,
        wt.DWORD,
        ct.POINTER(Blob),
    ]
    transform.restype = wt.BOOL
    data = ct.create_string_buffer(value)
    source = Blob(len(value), ct.cast(data, ct.c_void_p))
    output = Blob()
    if not transform(ct.byref(source), None, None, None, None, 1, ct.byref(output)):
        raise RuntimeError("Cannot access the local key under this Windows account.")
    try:
        return ct.string_at(output.data, output.size)
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(output.data))


def _create(path: Path, value: bytes) -> None:
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    except FileExistsError:
        return
    with os.fdopen(fd, "wb") as f:
        f.write(value)


def initialize() -> None:
    directory = _state()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    credentials = [directory / "db-admin", directory / "db-user"]
    if any(path.exists() for path in credentials) and not all(
        path.is_file() for path in credentials
    ):
        raise RuntimeError("Local state is incomplete. Restore the original credentials.")
    encryption_key()
    for path in credentials:
        if not path.exists():
            _create(path, secrets.token_hex(32).encode())


def encryption_key() -> bytes:
    """Keep encrypted data recoverable across restarts under one local account."""
    path = _state() / "artifacts.key"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.exists():
        if (path.parent / "db-user").exists() or (path.parent / "db-admin").exists():
            raise RuntimeError("Local state is incomplete. Restore the original artifact key.")
        _create(path, _dpapi(secrets.token_bytes(32), protect=True))
    key = _dpapi(path.read_bytes(), protect=False)
    if len(key) != 32:
        raise RuntimeError("Invalid artifact key. Restore the original local state.")
    return key


def _password() -> str:
    try:
        password = (_state() / "db-user").read_text(encoding="ascii")
    except FileNotFoundError:
        raise RuntimeError("Run python -m core.local first.") from None
    if len(password) != 64 or any(c not in "0123456789abcdef" for c in password):
        raise RuntimeError("Invalid credential file. Restore the original local state.")
    return password


def database_url() -> str:
    uri = os.environ.get("DEFORGE_DATABASE_URL")
    if uri is None:
        uri = f"postgresql://deforge:{_password()}@127.0.0.1:55432/deforge"
    try:
        parsed = urlsplit(uri)
        fields = conninfo_to_dict(uri)
        if (
            parsed.scheme in {"postgresql", "postgres"}
            and parsed.hostname == fields.get("host") == "127.0.0.1"
            and not parsed.query
            and not parsed.fragment
            and set(fields) <= {"user", "password", "dbname", "port", "host"}
        ):
            # Explicit hostaddr prevents libpq's PGHOSTADDR overriding the hostname.
            return uri + "?hostaddr=127.0.0.1"
    except (ValueError, Error):
        pass
    raise ValueError("Require a PostgreSQL URL on 127.0.0.1 without query parameters.")


def main() -> None:
    if "DEFORGE_DATABASE_URL" in os.environ:
        raise SystemExit("Unset DEFORGE_DATABASE_URL before initializing Docker.")
    host = os.environ.get("DOCKER_HOST")
    if not host or os.environ.get("DOCKER_CONTEXT"):
        host = subprocess.check_output(
            ["docker", "context", "inspect", "--format", '{{(index .Endpoints "docker").Host}}'],
            text=True,
        ).strip()
    if not host.startswith(("unix:///", "npipe:////./pipe/")):
        raise SystemExit("Choose a local Docker context before setup.")
    initialize()
    env = {**os.environ, "DEFORGE_STATE_DIR": _state().as_posix()}
    compose = ["docker", "compose", "-f", str(ROOT / "compose.yaml")]
    subprocess.run([*compose, "up", "-d", "--wait", "db"], env=env, check=True)
    # Local psql over the container socket. Pass the random password via stdin
    # only during role creation, never on the command line. Keep the app unprivileged.
    sql = f"""
DO $setup$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'deforge') THEN
        CREATE ROLE deforge LOGIN PASSWORD '{_password()}';
    END IF;
END $setup$;
GRANT CREATE ON DATABASE deforge TO deforge;
GRANT USAGE, CREATE ON SCHEMA public TO deforge;
"""
    result = subprocess.run(
        [
            *compose,
            "exec",
            "-T",
            "db",
            "psql",
            "-X",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            "-d",
            "deforge",
        ],
        env=env,
        input=sql,
        text=True,
        capture_output=True,
    )
    if result.returncode:
        raise SystemExit("Local PostgreSQL role setup failed. Check docker compose ps.")
    import psycopg

    with psycopg.connect(database_url(), connect_timeout=5) as conn:
        conn.execute("SELECT 1")
    print("Local PostgreSQL is ready on 127.0.0.1:55432.")


if __name__ == "__main__":
    main()
