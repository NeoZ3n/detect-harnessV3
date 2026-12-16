"""Offline HTTP boundary tests. No database or provider process required."""

import json
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from core.api import create_app
from core.runtime import Problem

ORIGIN = "http://127.0.0.1:3000"
RUN = str(uuid4())
TOKEN = "one-use-test-token"
START = {
    "workflow": "handoff",
    "fixture": "print-room",
    "scenario": "normal",
    "max_cost_microusd": 6000,
}
DECISION = {"review_id": str(uuid4()), "revision": 1, "sha256": "c" * 64, "decision": "approve"}


@pytest.fixture
def runtime():
    stub = Mock()
    stub.list_runs.return_value = {"runs": []}
    stub.command.return_value = {"id": RUN}
    stub.detail.return_value = {"id": RUN, "review": {"etag": '"draft"'}}
    stub.events.return_value = {"events": []}
    return stub


def browser(app, base=ORIGIN, host="127.0.0.1"):
    return TestClient(app, base_url=base, client=(host, 51000), headers={"Origin": base})


@pytest.fixture
def client(runtime):
    with browser(create_app(runtime=runtime, token=TOKEN)) as session:
        yield session


def login(client, token=TOKEN):
    response = client.post("/api/session", json={"token": token})
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "samesite=strict" in response.headers["set-cookie"].lower()
    assert response.headers["cache-control"] == "no-store"
    csrf = response.json()["csrf"]
    assert csrf and csrf != token
    assert client.get("/api/session").json() == {"csrf": csrf}
    return {"X-CSRF-Token": csrf, "Idempotency-Key": str(uuid4())}


def test_require_login_and_exact_loopback_origin(client, runtime):
    assert client.get("/api/runs").status_code == 401
    assert client.get(f"/api/runs/{RUN}/events").status_code == 401
    assert client.post("/api/runs", json=START).status_code == 401
    assert client.post("/api/session", json={"token": "wrong"}).status_code == 401
    for headers in (
        {"Origin": "null"},
        {"Origin": "http://localhost:3000"},
        {"Host": "attacker.invalid"},
        {"Host": "127.0.0.1:3001"},
    ):
        assert (
            client.post("/api/session", headers=headers, json={"token": TOKEN}).status_code == 403
        )
    del client.headers["origin"]
    assert client.post("/api/session", json={"token": TOKEN}).status_code == 403
    client.headers["Origin"] = ORIGIN
    valid = login(client)
    assert client.post("/api/session", json={"token": TOKEN}).status_code == 401
    for headers in (
        {"X-CSRF-Token": ""},
        {"X-CSRF-Token": "forged"},
        {"Host": "localhost:3000"},
        {"Origin": "https://attacker.invalid"},
        {"Sec-Fetch-Site": "cross-site"},
    ):
        assert (
            client.post(
                f"/api/runs/{RUN}/decisions", headers=valid | headers, json=DECISION
            ).status_code
            == 403
        )
    runtime.command.assert_not_called()


def test_remote_peer_and_forged_forwarding_denied(runtime):
    with browser(create_app(runtime=runtime, token=TOKEN), host="192.0.2.7") as c:
        assert (
            c.post(
                "/api/session", headers={"X-Forwarded-For": "127.0.0.1"}, json={"token": TOKEN}
            ).status_code
            == 403
        )


def test_rotate_token_on_idle_signout_and_restart(runtime):
    now = [0.0]
    codes = []
    app = create_app(runtime=runtime, announce=codes.append, clock=lambda: now[0])
    with browser(app, base="http://localhost:3000") as c:
        login(c, codes[0])
        now[0] = 1799
        assert c.get("/api/runs").status_code == 200
        now[0] += 1800
        assert c.get("/api/runs").status_code == 401
        assert len(codes) == 2
        assert c.post("/api/session", json={"token": codes[0]}).status_code == 401
        valid = login(c, codes[1])
        assert c.delete("/api/session", headers=valid).status_code == 204
        assert c.get("/api/session").status_code == 401
        assert len(set(codes)) == 3
        login(c, codes[2])
        cookies = c.cookies
    with browser(app, base="http://localhost:3000") as restarted:
        restarted.cookies.update(cookies)
        assert restarted.get("/api/session").status_code == 401
        assert len(set(codes)) == 4


def test_routes_and_preconditions(client, runtime):
    headers = login(client)
    assert client.get("/api/runs").json() == {"runs": []}
    assert client.post("/api/runs", json=START, headers=headers).status_code == 202
    runtime.command.assert_called_once_with("start", None, START, headers["Idempotency-Key"], None)
    path = f"/api/runs/{RUN}"
    assert client.get(path).headers["etag"] == '"draft"'
    assert client.get(path + "/events?after=2").json() == {"events": []}
    runtime.events.assert_called_once_with(RUN, 2)
    for action, body in (
        ("decisions", DECISION),
        ("edits", {"choice": "edit"}),
        ("cancel", {}),
        ("reconcile", {"action": "settle"}),
        ("delete", None),
    ):
        key = str(uuid4())
        h = headers | {"Idempotency-Key": key}
        if action in ("decisions", "edits"):
            assert client.post(path + "/" + action, json=body, headers=h).status_code == 428
            h["If-Match"] = '"draft"'
        if action == "delete":
            assert client.delete(path, headers=h).status_code == 204
        else:
            assert client.post(path + "/" + action, json=body, headers=h).json() == {"id": RUN}
        runtime.command.assert_called_with(action, RUN, body or {}, key, h.get("If-Match"))


def test_validation_does_not_disclose_input(client, runtime):
    valid = login(client)
    assert (
        client.post(
            "/api/runs", json=START, headers={"X-CSRF-Token": valid["X-CSRF-Token"]}
        ).status_code
        == 428
    )
    assert (
        client.post("/api/runs", json=START, headers=valid | {"Idempotency-Key": "bad"}).status_code
        == 422
    )
    for change in (
        {"source": "PRIVATE"},
        {"fixture": "../../PRIVATE"},
        {"scenario": "PRIVATE"},
        {"max_cost_microusd": True},
        {"max_cost_microusd": "200"},
        {"max_cost_microusd": 6001},
    ):
        response = client.post("/api/runs", json=START | change, headers=valid)
        assert response.status_code == 422
        assert "PRIVATE" not in response.text
    h = valid | {"If-Match": '"draft"'}
    for body in ({"summary": "PRIVATE"}, {"choice": "PRIVATE"}):
        response = client.post(f"/api/runs/{RUN}/edits", json=body, headers=h)
        assert response.status_code == 422
        assert "PRIVATE" not in response.text
    for change in (
        {"revision": True},
        {"decision": "maybe"},
        {"sha256": "x" * 64},
        {"actor": "override"},
    ):
        assert (
            client.post(f"/api/runs/{RUN}/decisions", json=DECISION | change, headers=h).status_code
            == 422
        )
    assert client.get(f"/api/runs/{RUN}/events?after=-1").status_code == 422
    runtime.command.assert_not_called()


def test_runtime_failures(client, runtime):
    valid = login(client)
    runtime.command.side_effect = Problem(412, "Review changed.")
    response = client.post(
        f"/api/runs/{RUN}/decisions", headers=valid | {"If-Match": '"old"'}, json=DECISION
    )
    assert response.status_code == 412
    assert response.json() == {"detail": "Review changed."}
    runtime.list_runs.side_effect = RuntimeError("PRIVATE")
    response = client.get("/api/runs")
    assert response.status_code >= 500
    assert "PRIVATE" not in response.text


def test_registered_names_checked_by_runtime_and_zero_budget_allowed(client, runtime):
    h = login(client)
    alternate = START | {"workflow": "second", "fixture": "test-case", "max_cost_microusd": 0}
    assert client.post("/api/runs", json=alternate, headers=h).status_code == 202
    runtime.command.assert_called_once_with("start", None, alternate, h["Idempotency-Key"], None)
    assert client.put("/api/runs", headers=h).status_code == 405
    assert client.get("/api/missing").status_code == 404


def test_sample_decisions_keep_exact_review_digest(client, runtime):
    headers = login(client)
    samples = Path(__file__).resolve().parents[1] / "examples/handoff/decisions.json"
    for decision in json.loads(samples.read_text()).values():
        key = str(uuid4())
        etag = '"' + decision["review_id"] + '"'
        result = client.post(
            f"/api/runs/{RUN}/decisions",
            json=decision,
            headers=headers | {"Idempotency-Key": key, "If-Match": etag},
        )
        assert result.status_code == 200
        runtime.command.assert_called_with("decisions", RUN, decision, key, etag)


def test_static_shell_restricts_network_sources(runtime, tmp_path):
    (tmp_path / "index.html").write_text("<h1>Offline</h1>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("void 0")
    with browser(create_app(runtime=runtime, token=TOKEN, web_root=tmp_path)) as c:
        shell = c.get("/")
        assert shell.status_code == 200
        assert "frame-ancestors 'none'" in shell.headers["content-security-policy"]
        assert "connect-src 'self'" in shell.headers["content-security-policy"]
        assert c.get("/assets/app.js").text == "void 0"
        assert c.get("/openapi.json").status_code == 404
        assert c.get("/docs").status_code == 404
        assert c.get("/examples/handoff/fixture.json").status_code == 404


def test_offline_guard_denies_outbound_addresses_and_dns():
    from core.__main__ import offline_guard

    for operation in ("connect", "bind", "sendto", "sendmsg"):
        offline_guard("socket." + operation, (None, ("127.0.0.1", 3000)))
        for host in ("0.0.0.0", "::", "192.0.2.10", "example.invalid", "::ffff:192.0.2.1"):
            with pytest.raises(PermissionError):
                offline_guard("socket." + operation, (None, (host, 80)))
    offline_guard("socket.getaddrinfo", ("127.0.0.1", 3000, 0, 0, 0))
    for event in ("getaddrinfo", "getnameinfo", "gethostbyname", "gethostbyaddr"):
        with pytest.raises(PermissionError):
            offline_guard("socket." + event, ("example.invalid",))
