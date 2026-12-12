"""Local diagnostics. Output is restricted to public routing metadata."""

from contextlib import contextmanager
import fcntl
import json
import sqlite3
import time

import adapters
import journal
import settings


@contextmanager
def database(root, writable=False):
    path = root / "mail.sqlite"
    if not path.is_file() or path.is_symlink():
        raise RuntimeError("Delivery history missing. Run configure or init first.")
    settings.private(root)
    db = sqlite3.connect(path.as_uri() + ("?mode=rw" if writable else "?mode=ro"), uri=True)
    db.row_factory = sqlite3.Row
    try:
        if db.execute("PRAGMA user_version").fetchone()[0] != journal.VERSION:
            raise RuntimeError("Journal needs migration. Back it up and run one tick.")
        yield db
    finally:
        db.close()


def status(db):
    now = int(time.time())

    def counts(sql):
        return {r[0]: r[1] for r in db.execute(sql)}

    return {
        "last_scan": dict(db.execute("SELECT name,value FROM checkpoint")).get("scan"),
        "requests": counts(
            "SELECT state,count(*) FROM mail WHERE target IS NOT NULL GROUP BY state"
        ),
        "webhook_returns": counts("SELECT state,count(*) FROM hook_returns GROUP BY state"),
        "cloud_returns": counts("SELECT state,count(*) FROM cloud_returns GROUP BY state"),
        "answers": counts("SELECT kind,count(*) FROM replies WHERE kind IS NOT NULL GROUP BY kind"),
        "receipts": db.execute("SELECT count(*) FROM replies WHERE receipt IS NOT NULL").fetchone()[
            0
        ],
        "invalid": db.execute("SELECT count(*) FROM mail WHERE state='invalid'").fetchone()[0],
        "attention": [
            r[0]
            for r in db.execute(
                """SELECT id FROM mail WHERE state IN ('uncertain','failed')
                    OR (state='accepted' AND sent<?) UNION SELECT reply FROM hook_returns
                    WHERE state IN ('uncertain','failed') UNION SELECT reply FROM cloud_returns
                    WHERE state='uncertain' LIMIT 50""",
                (now - 1800,),
            )
        ],
    }


def agents(root):
    config = settings.load(root) if settings.configured(root) else {}
    output = {
        "reader": config.get("reader", "mcp" if config else "cli"),
        "adapters": {t: adapters.kind(t, h) for t, h in adapters.hooks(config).items()},
        "cloud": adapters.cloud_enabled(config),
        "projects": [],
        "identities": sorted(config.get("agents", {})),
    }
    if (root / "mail.sqlite").is_file():
        with database(root) as db:
            output["projects"] = [
                r[0] for r in db.execute("SELECT project FROM project_routes ORDER BY project")
            ]
    return output


def trace(db, mid):
    if not adapters.ID.fullmatch(mid):
        raise ValueError("Invalid message ID")
    row = db.execute(
        """SELECT m.id,m.sender,m.recipient,m.kind,m.state,m.attempts,m.problem,m.ack,
                r.message_id reply,r.kind answer,r.receipt,
                coalesce(c.state,h.state) return_state,h.problem return_problem
                FROM mail m LEFT JOIN replies r ON m.id=r.parent
                 AND m.sender=r.recipient AND m.target=r.sender
                LEFT JOIN cloud_returns c ON m.id=c.request LEFT JOIN hook_returns h ON m.id=h.request
                WHERE m.id=coalesce((SELECT parent FROM replies WHERE message_id=?),
                    (SELECT thread FROM mail WHERE id=?),?)""",
        (mid, mid, mid),
    ).fetchone()
    if not row:
        raise ValueError("Unknown message. Check the ID and the selected state directory.")
    events = [
        dict(r)
        for r in db.execute("SELECT at,event FROM events WHERE mid=? ORDER BY seq", (row["id"],))
    ]
    return {**dict(row), "events": events}


def inbox_query(address, limit):
    if not adapters.ADDRESS.fullmatch(address) or not 1 <= limit <= 500:
        raise ValueError("Supply an agent address and a limit between 1 and 500")


def live_inbox(call, address, limit):
    """Report headers from the selected reader without creating a delivery journal."""
    import agent_dispatch as app

    inbox_query(address, limit)
    result = []
    for slug in app.brain["message_slugs"](call):
        meta = app.brain["message_page"](call, slug)["frontmatter"]
        targets = meta["to"]
        if (
            not adapters.ID.fullmatch(meta["id"])
            or not adapters.ID.fullmatch(meta["thread_id"])
            or not adapters.ADDRESS.fullmatch(meta["from"])
            or not targets
            or not all(isinstance(t, str) and adapters.ADDRESS.fullmatch(t) for t in targets)
            or meta["kind"] not in ("info", "request", "ack", "result", "blocked", "receipt")
        ):
            raise ValueError("Invalid message envelope")
        if meta["from"] == address or address not in targets and "all" not in targets:
            continue
        result.append(
            dict(
                id=meta["id"],
                thread=meta["thread_id"],
                sender=meta["from"],
                recipient=",".join(targets),
                kind=meta["kind"],
                state="stored",
            )
        )
        if len(result) == limit:
            break
    return result


def inbox(db, address, limit):
    inbox_query(address, limit)
    return [
        dict(row)
        for row in db.execute(
            """SELECT id,thread,sender,recipient,kind,state
        FROM mail WHERE sender!=? AND (instr(','||recipient||',', ','||?||',')>0 OR recipient='all')
        ORDER BY rowid DESC LIMIT ?""",
            (address, address, limit),
        )
    ]


def retry(root, mid, confirmed):
    if not confirmed:
        raise ValueError(
            "Check the provider and mailbox first. Add --confirm-not-delivered only if verified."
        )
    if not adapters.ID.fullmatch(mid):
        raise ValueError("Invalid message ID")
    with database(root, writable=True) as db, (root / "tick.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Delivery cycle busy. Check trace after it finishes.") from None
        with db:
            db.execute("BEGIN IMMEDIATE")
            parent = db.execute(
                "SELECT parent FROM replies WHERE message_id=? AND receipt IS NULL", (mid,)
            ).fetchone()
            if parent:
                changed = db.execute(
                    """UPDATE hook_returns SET state='pending',due=0,problem=NULL
                 WHERE reply=? AND state IN ('failed','uncertain')""",
                    (mid,),
                ).rowcount
                changed += db.execute(
                    """UPDATE cloud_returns SET state='waiting'
                 WHERE reply=? AND state='uncertain'""",
                    (mid,),
                ).rowcount
            else:
                changed = db.execute(
                    """UPDATE mail SET state='pending',due=0,problem=NULL
                 WHERE id=? AND sent IS NOT NULL AND state IN ('failed','uncertain') AND ack IS NULL
                 AND NOT EXISTS (SELECT 1 FROM replies WHERE parent=mail.id)""",
                    (mid,),
                ).rowcount
            if changed != 1:
                raise ValueError(
                    "Only failed or uncertain sends can be requeued. Use the reply ID for a return."
                )
            journal.record(db, parent[0] if parent else mid, "operator-requeued")
    return {"id": mid, "state": "pending", "delivery": "next tick"}


def display(value, as_json):
    if as_json:
        print(json.dumps(value, sort_keys=True))
    elif isinstance(value, list):
        print("ID / FROM / TO / KIND / STATE")
        for r in value:
            print("  ".join(str(r[k]) for k in ("id", "sender", "recipient", "kind", "state")))
        if not value:
            print("No matching mail.")
    else:
        for name, item in value.items():
            label = name.replace("_", " ")
            if name == "events":
                for event in item:
                    print(f"  {event['at']}  {event['event']}")
                continue
            if isinstance(item, dict):
                item = ", ".join(f"{k}={v}" for k, v in item.items()) or "-"
            if isinstance(item, list):
                item = ", ".join(item) or "-"
            print(f"{label:<19}  {item if item is not None else '-'}")
