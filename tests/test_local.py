"""The local launcher must never select a non-loopback database."""

import os

import pytest
from psycopg.conninfo import conninfo_to_dict

from core import local


@pytest.fixture(autouse=True)
def private_state(tmp_path, monkeypatch):
    monkeypatch.setenv("DEFORGE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("DEFORGE_DATABASE_URL", raising=False)
    return tmp_path / "state"


def test_setup_keeps_key_and_credentials(private_state):
    local.initialize()
    key, uri = local.encryption_key(), local.database_url()
    local.initialize()
    assert len(key) == 32
    assert local.encryption_key() == key
    assert local.database_url() == uri
    config = conninfo_to_dict(uri)
    assert config["host"] == "127.0.0.1"
    assert config["port"] == "55432"
    assert config["user"] == config["dbname"] == "deforge"
    assert len(config["password"]) >= 32
    if os.name != "nt":
        assert all(f.stat().st_mode & 0o077 == 0 for f in private_state.iterdir())
        assert private_state.stat().st_mode & 0o077 == 0
    else:
        assert key not in (private_state / "artifacts.key").read_bytes()


@pytest.mark.parametrize(
    "uri",
    [
        "postgresql://person:secret@external.invalid/deforge",
        "postgresql://127.0.0.1:55432/db?hostaddr=192.0.2.20",
        "postgresql://127.0.0.1/db?host=external.invalid",
        "postgresql://127.0.0.1,external.invalid/db",
        "postgresql:///db?service=some_external_server",
        "postgresql://127.0.0.1/db?service=external_server",
        "",
    ],
)
def test_reject_remote_or_ambiguous_url(monkeypatch, uri):
    monkeypatch.setenv("DEFORGE_DATABASE_URL", uri)
    with pytest.raises(ValueError) as err:
        local.database_url()
    assert "secret" not in str(err.value)


def test_explicit_local_url(monkeypatch):
    monkeypatch.setenv("DEFORGE_DATABASE_URL", "postgresql://127.0.0.1:6543/unit_test")
    params = conninfo_to_dict(local.database_url())
    assert params["host"] == params["hostaddr"] == "127.0.0.1"
    assert params["port"] == "6543"


def test_corrupt_key_stops_startup(private_state):
    local.initialize()
    key_path = private_state / "artifacts.key"
    key_path.write_bytes(b"invalid")
    with pytest.raises(RuntimeError):
        local.encryption_key()
    assert key_path.read_bytes() == b"invalid"


def test_missing_key_cannot_silently_replace_existing_data_key(private_state):
    local.initialize()
    key_path = private_state / "artifacts.key"
    key_path.rename(private_state / "moved.key")
    for action in [local.initialize, local.encryption_key]:
        with pytest.raises(RuntimeError, match="incomplete"):
            action()
        assert not key_path.exists()


def test_remote_docker_host_blocks_setup(monkeypatch, private_state):
    monkeypatch.setenv("DOCKER_HOST", "ssh://somewhere.invalid")
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    with pytest.raises(SystemExit, match="local Docker"):
        local.main()
    assert not private_state.exists()
