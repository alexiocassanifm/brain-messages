"""SQLite metadata journal. Never store message bodies or webhook credentials here."""

from datetime import datetime, timedelta, timezone
import time

VERSION = 2


def bounded(config, key, default, low, high):
    value = config.get(key, default)
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{key} must be an integer from {low} to {high}")
    return value


def prepare(db, baseline):
    old = db.execute("PRAGMA user_version").fetchone()[0]
    if baseline and old:
        raise RuntimeError("Mailbox already initialized")
    if baseline:
        db.execute("""CREATE TABLE IF NOT EXISTS mail(id TEXT PRIMARY KEY, sender TEXT,
                   target TEXT, state TEXT, sent INTEGER, attempts INTEGER DEFAULT 0,
                   due INTEGER DEFAULT 0)""")
        db.execute("""CREATE TABLE IF NOT EXISTS replies(parent TEXT,sender TEXT,
                   recipient TEXT,PRIMARY KEY(parent,sender,recipient))""")
        if db.execute("SELECT 1 FROM mail LIMIT 1").fetchone():
            raise RuntimeError("Mailbox already initialized")
    elif old not in (1, VERSION):
        raise RuntimeError("Incomplete or unsupported delivery journal")
    db.execute(
        "CREATE TABLE IF NOT EXISTS codex_origins(request TEXT PRIMARY KEY, session TEXT NOT NULL)"
    )
    if old == VERSION:
        return
    db.execute("""CREATE TABLE IF NOT EXISTS cloud_returns(
        request TEXT PRIMARY KEY, session TEXT NOT NULL, reply TEXT, sent INTEGER,
        state TEXT NOT NULL DEFAULT 'waiting')""")
    db.execute(
        "CREATE TABLE IF NOT EXISTS cloud_sessions(key TEXT PRIMARY KEY, session TEXT NOT NULL)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS project_routes(project TEXT PRIMARY KEY,session TEXT NOT NULL)"
    )
    db.execute("""CREATE TABLE IF NOT EXISTS hook_returns(request TEXT PRIMARY KEY,
        reply TEXT UNIQUE NOT NULL, target TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
        attempts INTEGER DEFAULT 0, due INTEGER DEFAULT 0, sent INTEGER, problem TEXT)""")
    if old == 1 and db.execute("SELECT 1 FROM sqlite_master WHERE name='grok_returns'").fetchone():
        db.execute("""INSERT OR IGNORE INTO hook_returns(request,reply,target,state,attempts,due,sent)
                   SELECT request,reply,'grok.chief-of-staff',state,attempts,due,sent FROM grok_returns""")
    db.execute("""CREATE TABLE IF NOT EXISTS project_signups(
        request TEXT PRIMARY KEY, project TEXT NOT NULL, session_key TEXT NOT NULL,
        origin TEXT NOT NULL, challenge TEXT, created INTEGER NOT NULL,
        sent INTEGER, confirmed INTEGER, notified INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS enrollments(request TEXT PRIMARY KEY,origin TEXT,
        project TEXT,challenge TEXT,sent INTEGER,registered TEXT)""")
    for table, columns in (
        (
            "mail",
            (
                "kind TEXT",
                "thread TEXT",
                "parent TEXT",
                "recipient TEXT",
                "received INTEGER",
                "problem TEXT",
                "ack TEXT",
            ),
        ),
        ("replies", ("message_id TEXT", "kind TEXT", "receipt TEXT")),
    ):
        present = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
        for column in columns:
            if column.split()[0] not in present:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
    db.execute("CREATE TABLE IF NOT EXISTS checkpoint(name TEXT PRIMARY KEY, value TEXT NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY,
                mid TEXT NOT NULL, at INTEGER NOT NULL, event TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS events_by_message ON events(mid,seq)")
    db.execute("CREATE INDEX IF NOT EXISTS mail_sent ON mail(target,sent)")
    db.execute("CREATE INDEX IF NOT EXISTS mail_pending ON mail(state,target,due)")
    db.execute("CREATE INDEX IF NOT EXISTS mail_thread ON mail(thread)")
    db.execute("CREATE INDEX IF NOT EXISTS reply_ids ON replies(message_id)")
    db.execute("CREATE INDEX IF NOT EXISTS hook_pending ON hook_returns(state,due)")
    db.execute("CREATE INDEX IF NOT EXISTS cloud_pending ON cloud_returns(state)")
    db.execute(f"PRAGMA user_version={VERSION}")


def record(db, mid, event):
    db.execute("INSERT INTO events(mid,at,event) VALUES(?,?,?)", (mid, int(time.time()), event))


def scan(db, call, rows, full=False, interval=21600):
    """Advance the server clock in the same transaction as the mailbox changes."""
    now = int(time.time())
    state = dict(db.execute("SELECT name,value FROM checkpoint"))
    full = full or now - int(state.get("full", 0)) >= interval
    since = None
    latest = None
    reliable = True
    if not full and state.get("latest"):
        latest = datetime.fromisoformat(state["latest"])
        # Include timestamp collisions and short visibility delays.
        since = (latest - timedelta(seconds=3)).isoformat()
    slugs = []
    for row in rows(call, since):
        slug = row["slug"]
        stamp = row.get("updated_at_iso") or row.get("updated_at")
        try:
            ts = datetime.fromisoformat(stamp)
            if ts.tzinfo is None:
                raise ValueError("Missing timezone")
            ts = ts.astimezone(timezone.utc)
            latest = max(latest, ts) if latest is not None else ts
        except (TypeError, ValueError, OverflowError):
            reliable = False
        slugs.append(slug)
    if latest and reliable:
        db.execute("INSERT OR REPLACE INTO checkpoint VALUES('latest',?)", (latest.isoformat(),))
    else:
        db.execute("DELETE FROM checkpoint WHERE name='latest'")
    if full:
        db.execute("INSERT OR REPLACE INTO checkpoint VALUES('full',?)", (str(now),))
    db.execute("INSERT OR REPLACE INTO checkpoint VALUES('scan',?)", (str(now),))
    return reversed(slugs)


def observe(db, meta):
    """Attach acknowledgements, answers and read receipts only to a matching envelope."""
    parent = meta.get("in_reply_to")
    mid, sender, to = meta["id"], meta["from"], meta["to"]
    kind = meta["kind"]
    if not isinstance(parent, str) or parent == mid or len(to) != 1:
        return
    if kind == "receipt":
        row = db.execute(
            """UPDATE replies SET receipt=? WHERE message_id=? AND parent=?
              AND sender=? AND recipient=? AND receipt IS NULL""",
            (mid, parent, meta["thread_id"], to[0], sender),
        )
        if row.rowcount:
            db.execute(
                """UPDATE hook_returns SET state='received', problem=NULL
                          WHERE request=? AND reply=?""",
                (meta["thread_id"], parent),
            )
            db.execute(
                """UPDATE cloud_returns SET state='received', reply=?
                          WHERE request=? AND (reply=? OR reply IS NULL)""",
                (parent, meta["thread_id"], parent),
            )
            record(db, meta["thread_id"], "receipt")
        return
    if meta.get("thread_id") != parent or kind not in ("ack", "result", "blocked"):
        return
    row = db.execute(
        """SELECT 1 FROM mail WHERE id=? AND sender=? AND target=?
                        AND state IN ('pending','accepted','uncertain','failed','answered')""",
        (parent, to[0], sender),
    ).fetchone()
    if not row:
        return
    if kind == "ack":
        if db.execute(
            """UPDATE mail SET ack=?, problem=NULL,
                    state=CASE WHEN state='answered' THEN state ELSE 'accepted' END
                    WHERE id=? AND ack IS NULL""",
            (mid, parent),
        ).rowcount:
            record(db, parent, "ack")
        return
    inserted = db.execute(
        """INSERT OR IGNORE INTO replies(parent,sender,recipient,message_id,kind)
                             VALUES(?,?,?,?,?)""",
        (parent, sender, to[0], mid, kind),
    )
    if inserted.rowcount:
        db.execute("UPDATE mail SET state='answered',problem=NULL WHERE id=?", (parent,))
        record(db, parent, kind)
    else:
        # A v1 journal could know the participants but lack the exact reply ID.
        db.execute(
            """UPDATE replies SET message_id=?,kind=? WHERE parent=?
                      AND sender=? AND recipient=? AND message_id IS NULL""",
            (mid, kind, parent, sender, to[0]),
        )
