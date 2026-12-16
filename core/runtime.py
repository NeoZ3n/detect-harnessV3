"""One resumable workflow at a time. Only the bundled provider can be selected."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from core.store import Store, digest


class Problem(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


ACTIVE = {"queued", "running", "awaiting_review", "needs_reconciliation"}
MAX_COST, MAX_TOKENS = 1000, 500
SCENARIOS = {"normal", "budget", "interrupt", "refusal", "repair", "invalid", "gate"}


def uid():
    return str(uuid4())


def utc():
    return datetime.now(UTC)


class Runtime:
    def __init__(self, store=None, clock=utc, fault=lambda _: None):
        from bundles import load
        from core.gateway import Gateway

        self.plan = load()
        self.gateway = Gateway(self.plan)
        self.store = store or Store.local()
        self.clock, self.fault = clock, fault
        self.steps = self.plan.steps
        self.store.migrate()

    @staticmethod
    def _get(db, rid, lock=False):
        query = "SELECT * FROM runs WHERE id=%s"
        row = db.execute(query + (" FOR UPDATE" if lock else ""), (rid,)).fetchone()
        if not row:
            raise Problem(404, "Run not found.")
        return row

    @staticmethod
    def _summary(row):
        return {k: row[k] for k in ("id", "status", "scenario")} | {
            k: row[k].isoformat() for k in ("created_at", "updated_at")
        }

    def list_runs(self):
        with self.store.connect() as db:
            runs = [
                self._summary(row)
                for row in db.execute("SELECT * FROM runs ORDER BY created_at DESC")
            ]
        return dict(
            runs=runs,
            sample=dict(
                workflow=self.plan.id,
                fixture=self.plan.fixture_id,
                title=self.plan.title,
                source=self.plan.source,
                masked=self.gateway.preview(),
                original=self.gateway.edit("compose"),
                edit=self.gateway.edit("edit"),
                max_cost_microusd=self.plan.limits.max_cost_microusd,
            ),
        )

    @staticmethod
    def _budget(db, r):
        row = db.execute(
            """
            SELECT count(*) FILTER(WHERE phase NOT IN ('released','reserved')) AS calls,
                coalesce(sum(cost) FILTER(WHERE phase='settled'),0) AS settled,
                coalesce(sum(c.tokens) FILTER(WHERE phase='settled'),0) AS tokens,
                coalesce(sum(amount),0) AS reserved
            FROM calls c LEFT JOIN holds h ON c.id=h.call_id WHERE run_id=%s
        """,
            (r["id"],),
        ).fetchone()
        return dict(row, cap=r["cap"])

    @staticmethod
    def _events(db, rid, after=0):
        return [
            dict(e, at=e["at"].isoformat())
            for e in db.execute(
                "SELECT seq,kind,at,step,cost FROM events WHERE run_id=%s AND seq>%s ORDER BY seq",
                (rid, after),
            )
        ]

    def events(self, id, after=0):
        with self.store.connect() as db, db.transaction():
            self._get(db, id)
            return dict(events=self._events(db, id, after))

    @staticmethod
    def _review(db, rid):
        row = db.execute(
            "SELECT id AS review_id, revision, sha256 FROM reviews WHERE run_id=%s AND state='pending'",
            (rid,),
        ).fetchone()
        if row:
            row["etag"] = '"' + row["review_id"] + '"'
        return row

    def detail(self, id):
        with self.store.connect() as db, db.transaction():
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            r = self._get(db, id)
            status, cursor = r["status"], r["cursor"]
            steps = []
            for i, s in enumerate(self.steps):
                stage = "pending"
                if i < cursor:
                    stage = "completed"
                elif i == cursor:
                    if status == "running":
                        stage = "running"
                    elif status in ("awaiting_review", "needs_reconciliation"):
                        stage = "waiting"
                    elif status != "queued":
                        stage = "failed"
                steps.append(dict(id=s.id, status=stage))
            brief = None
            if r["revision"] and r["pinned"] == self.plan.digest:
                try:
                    brief = self.store.read(db, id, self.steps[-3], r["revision"])
                except ValueError:
                    r["reason"] = "The saved revision could not be authenticated."
            return dict(
                self._summary(r),
                steps=steps,
                brief=brief,
                masked=self.gateway.preview() if r["pinned"] == self.plan.digest else "",
                revision=r["revision"],
                review=self._review(db, id) if brief else None,
                budget=self._budget(db, r),
                events=self._events(db, id),
                reason=r["reason"],
            )

    def _event(self, db, rid, kind, step=None, cost=None):
        db.execute(
            "INSERT INTO events(run_id,kind,step,at,cost) VALUES (%s,%s,%s,%s,%s)",
            (rid, kind, step, self.clock(), cost),
        )

    def _state(self, db, rid, status, reason=None, advance=False):
        db.execute(
            "UPDATE runs SET status=%s,reason=%s,updated_at=%s,cursor=cursor+%s WHERE id=%s",
            (status, reason, self.clock(), int(advance), rid),
        )

    def command(self, action, run_id, body, key, etag=None):
        # One operator. Lock on the command key before checking the prior response.
        kh = digest(key)
        fp = digest([action, run_id, body, etag])
        with self.store.connect() as db, db.transaction():
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 5))", (kh,))
            previous = db.execute("SELECT * FROM commands WHERE key_hash=%s", (kh,)).fetchone()
            if previous:
                if previous["fingerprint"] != fp:
                    raise Problem(409, "Command key has already been used.")
                return {"id": previous["run_id"]}
            if action == "start":
                run_id = self._start(db, body)
            else:
                row = self._get(db, run_id, True)
                if action in ("edits", "decisions"):
                    self._decide(db, row, action, body, etag)
                elif action == "cancel" and row["status"] in ACTIVE:
                    self._cancel(db, row)
                elif action == "delete":
                    self._delete(db, row)
                elif (
                    action == "reconcile"
                    and row["status"] == "needs_reconciliation"
                    and body == {"action": "settle"}
                ):
                    call = db.execute(
                        "SELECT * FROM calls WHERE run_id=%s AND phase='dispatching'", (run_id,)
                    ).fetchone()
                    if not call:
                        raise Problem(409, "No outstanding call.")
                    self._charge(db, call, MAX_TOKENS, MAX_COST)
                    self._event(db, run_id, "reconciled", call["step"], MAX_COST)
                    self._state(
                        db, run_id, "failed", "Maximum reserved amount settled. No retry was made."
                    )
                else:
                    raise Problem(409, "The run has changed. Refresh and try again.")
            db.execute("INSERT INTO commands VALUES (%s,%s,%s,%s)", (kh, fp, run_id, self.clock()))
            return {"id": run_id}

    def _start(self, db, body):
        if body.get("workflow") != self.plan.id or body.get("fixture") != self.plan.fixture_id:
            raise Problem(422, "Unknown bundled sample.")
        scenario = body.get("scenario", "normal")
        cap = body.get("max_cost_microusd", self.plan.limits.max_cost_microusd)
        if (
            scenario not in SCENARIOS
            or type(cap) is not int
            or not 0 <= cap <= self.plan.limits.max_cost_microusd
        ):
            raise Problem(422, "Invalid scenario or budget.")
        if scenario == "budget":
            cap = min(cap, 1399)
        rid, now = uid(), self.clock()
        db.execute(
            """INSERT INTO runs(id,pinned,scenario,status,cap,token_cap,created_at,updated_at)
                      VALUES(%s,%s,%s,'queued',%s,%s,%s,%s)""",
            (rid, self.plan.digest, scenario, cap, self.plan.limits.max_tokens, now, now),
        )
        self._event(db, rid, "queued")
        return rid

    def _open_review(self, db, rid, rev, checksum):
        db.execute(
            """INSERT INTO reviews(id,run_id,revision,sha256,state,created_at)
                      VALUES (%s,%s,%s,%s,'pending',%s)""",
            (uid(), rid, rev, checksum, self.clock()),
        )
        db.execute(
            "UPDATE runs SET revision=%s,updated_at=%s WHERE id=%s", (rev, self.clock(), rid)
        )

    def _decide(self, db, r, action, body, etag):
        rid = r["id"]
        if not etag:
            raise Problem(428, "A review version is required.")
        review = self._review(db, rid)
        if r["status"] != "awaiting_review" or not review or r["pinned"] != self.plan.digest:
            raise Problem(409, "This review is no longer pending.")
        if review["etag"] != etag:
            raise Problem(412, "This draft has changed. Review the latest revision.")
        step = self.steps[-1].id
        try:
            saved = self.store.read(db, rid, self.steps[-3], r["revision"])
        except ValueError:
            raise Problem(409, "The reviewed content is unavailable.") from None
        if digest(saved) != review["sha256"]:
            raise Problem(409, "The reviewed content is unavailable.")
        if action == "edits":
            try:
                value = self.gateway.edit(body["choice"])
                self.gateway.gate(value)
            except (KeyError, ValueError):
                raise Problem(422, "This edit is unavailable.") from None
            if digest(value) == review["sha256"]:
                raise Problem(409, "That revision is already selected.")
            rev = r["revision"] + 1
            checksum = self.store.save(db, rid, self.steps[-3], rev, value, self.clock())
            db.execute(
                "UPDATE reviews SET state='superseded',decided_at=%s WHERE id=%s",
                (self.clock(), review["review_id"]),
            )
            self._open_review(db, rid, rev, checksum)
            self._event(db, rid, "edited", step)
            return
        if any(body.get(k) != review[k] for k in ("review_id", "revision", "sha256")):
            raise Problem(409, "The submitted revision does not match the pending review.")
        if body.get("decision") not in ("approve", "reject"):
            raise Problem(422, "Invalid review decision.")
        approve = body["decision"] == "approve"
        result = "approved" if approve else "rejected"
        db.execute(
            "UPDATE reviews SET state=%s,decided_at=%s WHERE id=%s",
            (result, self.clock(), review["review_id"]),
        )
        self._state(db, rid, "completed" if approve else "rejected", advance=approve)
        self._event(db, rid, result, step)

    def _charge(self, db, call, tokens, cost):
        # Holding the run row lock serializes settlement with cancellation and deletion.
        hold = db.execute(
            "DELETE FROM holds WHERE call_id=%s RETURNING *", (call["id"],)
        ).fetchone()
        if not hold:
            return
        updated = db.execute(
            "UPDATE calls SET phase='settled',cost=%s,tokens=%s WHERE id=%s",
            (cost, tokens, call["id"]),
        )
        if updated.rowcount == 0:
            db.execute(
                "INSERT INTO late_settlements VALUES (%s,%s,%s,%s)",
                (call["id"], cost, tokens, self.clock()),
            )

    def _cancel(self, db, r):
        rid = r["id"]
        db.execute(
            "UPDATE reviews SET state='cancelled',decided_at=%s WHERE run_id=%s AND state='pending'",
            (self.clock(), rid),
        )
        self._stop_pending(db, rid)
        self._state(db, rid, "cancelled")
        self._event(db, rid, "cancelled")

    def _stop_pending(self, db, rid):
        for call in db.execute(
            "SELECT * FROM calls WHERE run_id=%s AND phase IN ('reserved','received')", (rid,)
        ):
            if call["phase"] == "reserved":
                db.execute("DELETE FROM holds WHERE call_id=%s", (call["id"],))
                db.execute("UPDATE calls SET phase='released' WHERE id=%s", (call["id"],))
            else:
                self._charge(db, call, call["tokens"], call["cost"])

    def _delete(self, db, r):
        self._stop_pending(db, r["id"])
        db.execute("DELETE FROM commands WHERE run_id=%s", (r["id"],))
        db.execute("DELETE FROM runs WHERE id=%s", (r["id"],))

    def cleanup(self):
        now = self.clock()
        with self.store.connect() as db, db.transaction():
            rows = db.execute(
                "SELECT * FROM runs WHERE updated_at<=%s FOR UPDATE", (now - timedelta(days=7),)
            ).fetchall()
            for r in rows:
                if r["updated_at"] <= now - timedelta(days=30):
                    self._delete(db, r)
                    continue
                self._stop_pending(db, r["id"])
                db.execute("DELETE FROM artifacts WHERE run_id=%s", (r["id"],))
                db.execute("DELETE FROM reviews WHERE run_id=%s", (r["id"],))
                db.execute("UPDATE runs SET revision=NULL WHERE id=%s", (r["id"],))
                if r["status"] in ACTIVE:
                    db.execute(
                        "UPDATE runs SET status='expired',reason='Run expired.' WHERE id=%s",
                        (r["id"],),
                    )
                    self._event(db, r["id"], "expired")
            db.execute(
                "DELETE FROM late_settlements WHERE settled_at<=%s", (now - timedelta(days=30),)
            )
            db.execute("DELETE FROM commands WHERE created_at<=%s", (now - timedelta(days=30),))

    def tick(self):
        """Advance at most one step under a database session lease.

        The lease disappears on process death. Never hold a transaction over a
        provider call. An unfinished dispatch on re-entry is therefore uncertain.
        """
        with self.store.connect() as db:
            if not db.execute(
                "SELECT pg_try_advisory_lock(hashtextextended(current_schema(), 8)) AS ok"
            ).fetchone()["ok"]:
                return
            with db.transaction():
                run = db.execute("""SELECT * FROM runs WHERE status IN ('queued','running')
                                ORDER BY updated_at,id LIMIT 1 FOR UPDATE SKIP LOCKED""").fetchone()
                if not run:
                    return
                rid = run["id"]
                if run["pinned"] != self.plan.digest:
                    self._stop_pending(db, rid)
                    self._state(db, rid, "failed", "Pinned bundle unavailable. Start a new run.")
                    self._event(db, rid, "bundle_changed")
                    return
                step = self.steps[run["cursor"]]
                if step.kind == "gate":
                    self._gate(db, run, step)
                    return
                call = db.execute(
                    """SELECT * FROM calls WHERE run_id=%s AND
                                    phase IN ('reserved','dispatching','received')""",
                    (rid,),
                ).fetchone()
                if call and call["phase"] == "dispatching":
                    self._state(
                        db,
                        rid,
                        "needs_reconciliation",
                        "Delivery is uncertain. No automatic retry.",
                    )
                    self._event(db, rid, "delivery_unknown", step.id)
                    return
                if call and call["phase"] == "received":
                    self._finish(db, run, step, call)
                    return
                if not call:
                    call = self._reserve(db, run, step)
                    if not call:
                        return
            self.fault("reserved")
            with db.transaction():
                run = self._get(db, rid, True)
                if run["status"] != "running":
                    return
                try:
                    previous = (
                        self.store.read(db, rid, self.steps[run["cursor"] - 1], 1)
                        if run["cursor"]
                        else None
                    )
                    request = self.gateway.prepare(step.id, previous)
                except ValueError:
                    self._stop_pending(db, rid)
                    self._state(db, rid, "failed", "Gateway denied this request.")
                    self._event(db, rid, "blocked", step.id)
                    return
                db.execute("UPDATE calls SET phase='dispatching' WHERE id=%s", (call["id"],))
                self._event(db, rid, "dispatched", step.id)
            self.fault("dispatching")
            receipt = self.gateway.dispatch(step.id, request, run["scenario"], call["attempt"])
            if run["scenario"] == "interrupt":
                # The synthetic transport drops this response. Recovery sees the
                # same durable state as a process killed after dispatch.
                return
            with db.transaction():
                if not self._record(db, rid, call, receipt):
                    return
            self.fault("received")
            with db.transaction():
                run = self._get(db, rid, True)
                if run["status"] == "running":
                    call = db.execute("SELECT * FROM calls WHERE id=%s", (call["id"],)).fetchone()
                    self._finish(db, run, step, call)
            self.fault("settled")

    def _gate(self, db, r, step):
        rid = r["id"]
        try:
            brief = self.store.read(db, rid, self.steps[-3], 1)
            self.gateway.gate(brief)
        except ValueError:
            self._state(db, rid, "failed", "Draft failed the review gate.")
            self._event(db, rid, "gate_failed", step.id)
            return
        self._open_review(db, rid, 1, digest(brief))
        self._state(db, rid, "awaiting_review", advance=True)
        self._event(db, rid, "validated", step.id)
        self._event(db, rid, "awaiting_review", self.steps[-1].id)

    def _reserve(self, db, r, step):
        rid = r["id"]
        budget = self._budget(db, r)
        if (
            budget["settled"] + budget["reserved"] + MAX_COST > r["cap"]
            or budget["tokens"] + MAX_TOKENS > r["token_cap"]
            or budget["calls"] >= self.plan.limits.max_calls
        ):
            self._state(
                db, rid, "budget_exhausted", "Insufficient remaining budget for another call."
            )
            self._event(db, rid, "budget_exhausted", step.id)
            return None
        attempt = db.execute(
            "SELECT count(*)+1 AS n FROM calls WHERE run_id=%s AND step=%s", (rid, step.id)
        ).fetchone()["n"]
        cid = uid()
        db.execute(
            "INSERT INTO holds VALUES (%s,%s,%s,%s)", (cid, MAX_COST, MAX_TOKENS, self.clock())
        )
        self._state(db, rid, "running")
        self._event(db, rid, "reserved", step.id, MAX_COST)
        return db.execute(
            """INSERT INTO calls(id,run_id,step,attempt,phase)
                             VALUES (%s,%s,%s,%s,'reserved') RETURNING *""",
            (cid, rid, step.id, attempt),
        ).fetchone()

    def _record(self, db, rid, call, receipt):
        row = db.execute("SELECT status FROM runs WHERE id=%s FOR UPDATE", (rid,)).fetchone()
        if not (
            isinstance(receipt, dict)
            and receipt.get("code") in ("ok", "refused", "invalid", "gate")
            and type(receipt.get("tokens")) is int
            and 0 <= receipt["tokens"] <= MAX_TOKENS
            and type(receipt.get("cost")) is int
            and 0 <= receipt["cost"] <= MAX_COST
        ):
            if row and row["status"] == "running":
                self._state(
                    db,
                    rid,
                    "needs_reconciliation",
                    "Invalid usage receipt. Budget held for review.",
                )
                self._event(db, rid, "invalid_receipt", call["step"])
            return False
        if not row or row["status"] != "running":
            # A cancellation/deletion raced the in-process provider. A receipt
            # only releases the hold once and must never resurrect content.
            self._charge(db, call, receipt["tokens"], receipt["cost"])
            return False
        saved = db.execute(
            """UPDATE calls SET phase='received',code=%s,tokens=%s,cost=%s
                           WHERE id=%s AND phase='dispatching' RETURNING id""",
            (receipt["code"], receipt["tokens"], receipt["cost"], call["id"]),
        ).fetchone()
        return bool(saved)

    def _finish(self, db, r, step, call):
        from .gateway import InvalidOutput, Refusal

        rid = r["id"]
        self._charge(db, call, call["tokens"], call["cost"])
        self._event(db, rid, "settled", step.id, call["cost"])
        try:
            result = self.gateway.result(step.id, call["code"])
        except Refusal:
            self._state(db, rid, "refused", "The provider declined this request.")
            self._event(db, rid, "refused", step.id)
        except InvalidOutput:
            if call["attempt"] <= step.max_repairs:
                self._event(db, rid, "repair", step.id)
            else:
                self._state(
                    db, rid, "failed", "Output is still invalid after the permitted repairs."
                )
                self._event(db, rid, "repair_limit", step.id)
        except ValueError:
            self._state(db, rid, "failed", "Invalid provider result.")
            self._event(db, rid, "failed", step.id)
        else:
            self.store.save(db, rid, step, 1, result, self.clock())
            self._state(db, rid, "running", advance=True)
            self._event(db, rid, "completed", step.id)
