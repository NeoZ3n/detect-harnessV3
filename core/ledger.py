"""Inspect simulated holds left behind by cancelled, expired or deleted runs."""

import argparse
from uuid import UUID

from .store import Store

_UNATTENDED = """SELECT h.call_id, h.amount, h.tokens, h.created_at
                 FROM holds h
                 LEFT JOIN calls c ON h.call_id=c.id
                 LEFT JOIN runs r ON c.run_id=r.id
                 WHERE r.id IS NULL OR r.status IN ('expired', 'cancelled', 'failed')"""


def outstanding(store):
    with store.connect() as db:
        return db.execute(_UNATTENDED + " ORDER BY h.created_at").fetchall()


def settle(store, call_id):
    # Acquire run locks before holds, in the same order used by the worker.
    with store.connect() as db, db.transaction():
        db.execute(
            "SELECT r.id FROM runs r JOIN calls c ON c.run_id=r.id WHERE c.id=%s FOR UPDATE OF r",
            (call_id,),
        )
        row = db.execute(
            "SELECT * FROM (" + _UNATTENDED + ") q WHERE q.call_id=%s", (call_id,)
        ).fetchone()
        if not row or not db.execute("DELETE FROM holds WHERE call_id=%s", (call_id,)).rowcount:
            return False
        if not db.execute(
            "UPDATE calls SET phase='settled',cost=%s,tokens=%s WHERE id=%s",
            (row["amount"], row["tokens"], call_id),
        ).rowcount:
            db.execute(
                "INSERT INTO late_settlements VALUES (%s,%s,%s,now())",
                (call_id, row["amount"], row["tokens"]),
            )
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--settle", type=UUID, metavar="CALL_ID", help="Settle one full simulated reservation."
    )
    args = parser.parse_args()
    store = Store.local()
    store.migrate()
    if args.settle:
        print(
            "Reservation settled."
            if settle(store, str(args.settle))
            else "No matching unattended hold."
        )
        return
    rows = outstanding(store)
    if not rows:
        print("No unattended holds.")
    for row in rows:
        print(
            row["call_id"],
            row["created_at"].isoformat(),
            row["amount"],
            "micro-USD",
            row["tokens"],
            "tokens",
        )


if __name__ == "__main__":
    main()
