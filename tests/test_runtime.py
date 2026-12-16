"""Offline integration tests. Each test gets its own new PostgreSQL schema."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from core.runtime import Problem, Runtime


def key():
    return str(uuid4())


def command(app, action, rid=None, data=None, token=None, tag=None):
    return app.command(action, rid, data or {}, token or key(), tag)


def start(app, scenario="normal", cap=6000, token=None):
    body = dict(workflow="handoff", fixture="print-room", scenario=scenario, max_cost_microusd=cap)
    return command(app, "start", data=body, token=token)["id"]


@pytest.fixture()
def app():
    from core.local import database_url
    from core.store import Store

    schema = "test_" + uuid4().hex
    url = database_url()
    with psycopg.connect(url, autocommit=True) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            store = Store(url, os.urandom(32), schema=schema)
            yield Runtime(store=store)
        finally:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def drain(app, rid):
    for _ in range(20):
        run = app.detail(rid)
        if run["status"] not in ("queued", "running"):
            return run
        app.tick()
    pytest.fail("did not reach a pause or terminal state")


def expect(status, fn, *args):
    with pytest.raises(Problem) as exc:
        fn(*args)
    assert exc.value.status == status


def test_idempotency_and_edit_race(app):
    token = key()
    rid = start(app, token=token)
    assert start(app, token=token) == rid
    expect(409, start, app, "normal", 2000, token)
    with ThreadPoolExecutor(3) as p:
        list(p.map(lambda _: app.tick(), range(8)))
    view = drain(app, rid)
    assert view["budget"] == {
        "settled": 1000,
        "tokens": 500,
        "reserved": 0,
        "calls": 2,
        "cap": 6000,
    }
    assert view["status"] == "awaiting_review"
    assert app.events(rid, view["events"][-1]["seq"]) == {"events": []}
    first = view["review"].copy()
    tag = first.pop("etag")
    expect(428, command, app, "edits", rid, {"choice": "edit"})
    expect(422, command, app, "edits", rid, {"choice": "outside"}, key(), tag)
    command(app, "edits", rid, {"choice": "edit"}, key(), tag)
    expect(412, command, app, "decisions", rid, dict(first, decision="approve"), key(), tag)
    reopened = Runtime(store=app.store)
    latest = reopened.detail(rid)
    assert latest["brief"] == app.list_runs()["sample"]["edit"]
    review = latest["review"]
    etag = review.pop("etag")
    assert review["revision"] == 2
    expect(409, command, reopened, "decisions", rid, dict(first, decision="approve"), key(), etag)
    approve = ("decisions", rid, dict(review, decision="approve"), key(), etag)
    assert command(reopened, *approve) == command(reopened, *approve)
    result = app.detail(rid)
    assert result["status"] == "completed"
    assert sum(e["kind"] == "approved" for e in result["events"]) == 1
    assert result["budget"]["calls"] == 2
    assert all(s["status"] == "completed" for s in result["steps"])


@pytest.mark.parametrize(
    "scenario,cap,expected,calls",
    [
        ("budget", 6000, "budget_exhausted", 1),
        ("normal", 1400, "awaiting_review", 2),
        ("normal", 0, "budget_exhausted", 0),
        ("refusal", 6000, "refused", 1),
        ("gate", 6000, "failed", 2),
        ("invalid", 6000, "failed", 3),
        ("repair", 6000, "awaiting_review", 3),
    ],
)
def test_scripted_cases(app, scenario, cap, expected, calls):
    run = drain(app, start(app, scenario, cap))
    assert run["status"] == expected
    assert run["budget"]["calls"] == calls
    assert run["budget"]["reserved"] == 0
    if expected != "awaiting_review":
        assert run["brief"] is None and run["review"] is None


def test_reconcile_once(app):
    rid = start(app, "interrupt")
    run = drain(app, rid)
    assert run["status"] == "needs_reconciliation"
    assert run["budget"]["reserved"] == 1000
    action = ("reconcile", rid, {"action": "settle"}, key())
    command(app, *action)
    command(app, *action)
    expect(409, command, app, "reconcile", rid, {"action": "settle"})
    final = app.detail(rid)
    assert final["status"] == "failed"
    assert final["budget"] == dict(cap=6000, calls=1, settled=1000, reserved=0, tokens=500)


class PowerLoss(BaseException):
    pass


@pytest.mark.parametrize("phase", ["reserved", "dispatching", "received", "settled"])
def test_unplanned_shutdown(app, phase):
    def crash(point):
        if point == phase:
            raise PowerLoss()

    app.fault = crash
    rid = start(app)
    with pytest.raises(PowerLoss):
        app.tick()
    run = drain(Runtime(store=app.store), rid)
    if phase == "dispatching":
        assert run["status"] == "needs_reconciliation"
        assert run["budget"]["reserved"] == 1000
    else:
        assert run["status"] == "awaiting_review"
        assert run["budget"]["calls"] == 2
        assert run["budget"]["settled"] == 1000


def test_encryption_rejection_and_expiry(app):
    now = datetime.now(UTC)
    app.clock = lambda: now
    rid = start(app)
    view = drain(app, rid)
    with app.store.connect() as db:
        blob = db.execute("SELECT ciphertext FROM artifacts WHERE run_id=%s", (rid,)).fetchall()
        assert len(blob) == 2
        assert all(b"proof" not in row["ciphertext"] for row in blob)
    assert "Mira Example" not in json.dumps(view)
    review = view["review"]
    tag = review.pop("etag")
    command(app, "decisions", rid, dict(review, decision="reject"), key(), tag)
    assert app.detail(rid)["status"] == "rejected"
    now += timedelta(days=6)
    app.cleanup()
    assert app.detail(rid)["brief"]
    now += timedelta(days=2)
    app.cleanup()
    assert app.detail(rid)["brief"] is None
    now += timedelta(days=23)
    app.cleanup()
    expect(404, app.detail, rid)


def test_pending_and_unsettled_deletion(app):
    rid = start(app, "interrupt")
    drain(app, rid)
    command(app, "cancel", rid)
    assert app.detail(rid)["status"] == "cancelled"
    params = ("delete", rid, {}, key())
    command(app, *params)
    command(app, *params)
    expect(404, app.detail, rid)
    with app.store.connect() as db:
        assert db.execute("SELECT sum(amount) AS total FROM holds").fetchone()["total"] == 1000


def test_corrupted_artifact_fails_closed_without_starving_queue(app):
    broken = start(app)
    app.tick()
    with app.store.connect() as db:
        db.execute(
            "UPDATE artifacts SET ciphertext = %s WHERE run_id=%s", (b"damaged" * 10, broken)
        )
    following = start(app)
    assert drain(app, broken)["status"] == "failed"
    assert drain(app, following)["status"] == "awaiting_review"


@pytest.mark.parametrize(
    "bad", [{"cost": 1001}, {"tokens": 501}, {"cost": -10}, {"tokens": True}, {"code": "unknown"}]
)
def test_bad_receipt_is_not_a_completed_call(app, monkeypatch, bad):
    monkeypatch.setattr(
        app.gateway, "dispatch", lambda *args: {"cost": 400, "tokens": 200, "code": "ok"} | bad
    )
    run = drain(app, start(app))
    assert run["status"] == "needs_reconciliation"
    assert run["budget"]["reserved"] == 1000
    assert run["budget"]["calls"] == 1 and not run["review"]


def test_late_duplicate_receipt_after_deletion(app):
    rid = start(app, "interrupt")
    drain(app, rid)
    with app.store.connect() as db:
        call = db.execute("SELECT * FROM calls WHERE run_id=%s", (rid,)).fetchone()
        command(app, "delete", rid)
        for _ in range(2):
            with db.transaction():
                assert not app._record(db, rid, call, {"tokens": 200, "cost": 400, "code": "ok"})
        assert db.execute("SELECT count(*) AS n FROM holds").fetchone()["n"] == 0
        assert db.execute("SELECT tokens,cost FROM late_settlements").fetchall() == [
            {"tokens": 200, "cost": 400}
        ]
    expect(404, app.detail, rid)


def test_token_cap_and_inactive_pause_expiry(app):
    rid = start(app)
    with app.store.connect() as db:
        db.execute("UPDATE runs SET token_cap=699 WHERE id=%s", (rid,))
    assert drain(app, rid)["budget"]["calls"] == 1
    assert app.detail(rid)["status"] == "budget_exhausted"
    rid = start(app)
    first = drain(app, rid)
    app.clock = lambda: datetime.fromisoformat(first["updated_at"]) + timedelta(days=7)
    app.cleanup()
    view = app.detail(rid)
    assert view["status"] == "expired" and not view["review"] and not view["brief"]


def test_disallowed_inputs_and_changed_bundle(app):
    expect(422, command, app, "start", None, {"workflow": "outside", "fixture": "print-room"})
    rid = start(app)
    with app.store.connect() as db:
        db.execute("UPDATE runs SET pinned='old' WHERE id=%s", (rid,))
    detail = drain(app, rid)
    assert detail["status"] == "failed"
    assert detail["budget"]["calls"] == 0


def test_resolve_orphan_once(app):
    from core.ledger import outstanding, settle

    rid = start(app, "interrupt")
    drain(app, rid)
    assert outstanding(app.store) == []
    command(app, "delete", rid)
    (orphan,) = outstanding(app.store)
    assert orphan["amount"] == 1000
    assert settle(app.store, orphan["call_id"])
    assert not settle(app.store, orphan["call_id"])
    assert outstanding(app.store) == []
    expect(404, app.detail, rid)


def test_masking_failure_releases_reservation(app, monkeypatch):
    def fail(*args):
        raise ValueError("sample leak should be withheld")

    monkeypatch.setattr(app.gateway, "prepare", fail)
    rid = start(app)
    app.tick()
    with app.store.connect() as db:
        assert not db.execute("SELECT * FROM holds").fetchall()
        assert (
            db.execute("SELECT phase FROM calls WHERE run_id=%s", (rid,)).fetchone()["phase"]
            == "released"
        )
        events = db.execute("SELECT kind FROM events").fetchall()
        assert not any(r["kind"] == "dispatched" for r in events)
        assert "sample leak" not in str(events)


def test_two_distinct_approvals_are_serialized(app):
    rid = start(app)
    view = drain(app, rid)
    review = view["review"]
    tag = review.pop("etag")

    def decide(decision):
        try:
            command(app, "decisions", rid, dict(review, decision=decision), key(), tag)
            return 200
        except Problem as e:
            return e.status

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(decide, ["approve", "reject"])) == [200, 409]
    assert len([e for e in app.events(rid)["events"] if e["kind"] in ("approved", "rejected")]) == 1
