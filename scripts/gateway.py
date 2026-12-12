"""Agent-scoped MCP operations over an exclusively owned GBrain mailbox."""

from contextlib import contextmanager, closing
from datetime import datetime, timezone
import fcntl
import hmac
import sqlite3

import adapters
import envelopes
import local_brain
import settings


class Mailbox:
    def __init__(self, root, config, *, run=None, wake=None):
        settings.private(root, create=True)
        if settings.validate(config).get("reader") != "gateway":
            raise ValueError("Gateway profile required")
        self.root, self.keys, self.run = root, config["agents"], run or local_brain.isolated(root)
        self.wake = wake
        with self.database() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS posts(
                seq INTEGER PRIMARY KEY, mid TEXT NOT NULL UNIQUE, sender TEXT NOT NULL,
                recipient TEXT NOT NULL, kind TEXT NOT NULL, thread TEXT NOT NULL,
                parent TEXT, digest TEXT NOT NULL, posted TEXT)""")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS terminal ON posts(parent)
                       WHERE kind IN ('result','blocked')""")
            db.execute("CREATE INDEX IF NOT EXISTS published ON posts(posted,seq)")
            db.execute("CREATE INDEX IF NOT EXISTS children ON posts(parent,kind)")

    @contextmanager
    def database(self):
        db = sqlite3.connect(self.root / "gateway.sqlite", timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @contextmanager
    def exclusive(self):
        # Serialize CLI access across the worker and HTTP handlers, including PGLite.
        with (self.root / "gateway.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def authenticate(self, header):
        if not isinstance(header, str) or not header.isascii():
            return None
        match = None
        for actor, key in self.keys.items():
            if hmac.compare_digest(header, "Bearer " + key):
                match = actor
        return match

    def check_parent(self, db, message):
        parent = message.get("in_reply_to")
        if not parent:
            return
        row = db.execute(
            "SELECT * FROM posts WHERE mid=? AND posted IS NOT NULL", (parent,)
        ).fetchone()
        kind, actor, receiver = message["kind"], message["from"], message["to"][0]
        if not row or row["thread"] != message["thread_id"]:
            raise ValueError("Invalid reply route")
        if (
            kind == "receipt"
            and db.execute(
                "SELECT 1 FROM posts WHERE parent=? AND kind='receipt' AND mid<>?",
                (parent, message["id"]),
            ).fetchone()
        ):
            raise ValueError("Read receipt already reserved")
        if kind == "info" and actor == "claude" and receiver == "hermes" and row["sender"] == actor:
            return
        if (
            row["sender"] != receiver
            or row["recipient"] != actor
            or (kind == "receipt" and row["kind"] not in ("result", "blocked"))
            or (kind != "receipt" and row["kind"] != "request")
        ):
            raise ValueError("Invalid reply route")

    def check_project_proof(self, db, message):
        if (
            message["from"] != adapters.CLAUDE
            or message["to"] != [adapters.GROK]
            or message["kind"] not in ("result", "blocked")
        ):
            return
        parent = message["in_reply_to"]
        slug = envelopes.PREFIX + parent
        fingerprint = db.execute("SELECT digest FROM posts WHERE mid=?", (parent,)).fetchone()[0]
        request = envelopes.verified_page(self.run("get", slug), slug, fingerprint)["frontmatter"]
        if request.get("mode") != "new" and "project" not in request:
            return
        # A rejected proof must leave the single terminal slot available for correction.
        from agent_dispatch import verified_enrollment

        path = self.root / "mail.sqlite"
        if not path.is_file() or message.get("registration_for") != parent:
            raise ValueError("Missing registration proof")
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as journal:
            if not verified_enrollment(journal, message):
                raise ValueError("Invalid registration proof")

    def send(self, actor, params):
        message = envelopes.prepare(actor, params, self.keys)
        mid, fingerprint = message["id"], envelopes.digest(message)
        slug = envelopes.PREFIX + mid
        with self.exclusive():
            with self.database() as db:
                row = db.execute("SELECT * FROM posts WHERE mid=?", (mid,)).fetchone()
                if row and (row["sender"] != actor or row["digest"] != fingerprint):
                    raise ValueError("Message ID unavailable")
                self.check_parent(db, message)
                page = self.run("get", slug, "--include-deleted", missing_ok=True)
                if not row:
                    self.check_project_proof(db, message)
                    if page is not None:
                        raise ValueError("Message ID unavailable")
                    try:
                        db.execute(
                            """INSERT INTO posts(mid,sender,recipient,kind,thread,parent,digest)
                                    VALUES(?,?,?,?,?,?,?)""",
                            (
                                mid,
                                actor,
                                message["to"][0],
                                message["kind"],
                                message["thread_id"],
                                message.get("in_reply_to"),
                                fingerprint,
                            ),
                        )
                    except sqlite3.IntegrityError:
                        raise ValueError("A terminal answer has already been reserved") from None
            # Reserve before GBrain I/O. Only an identical retry can finish an interrupted write.
            if page is None and (not row or not row["posted"]):
                self.run("put", slug, content=envelopes.render(message))
                page = self.run("get", slug)
            envelopes.verified_page(page, slug, fingerprint)
            with self.database() as db:
                changed = db.execute(
                    "UPDATE posts SET posted=? WHERE mid=? AND posted IS NULL",
                    (datetime.now(timezone.utc).isoformat(), mid),
                )
        if self.wake and changed.rowcount:
            self.wake()
        return {"slug": slug, "source_id": "default", "id": mid, "state": "stored"}

    def fetch(self, actor, slug):
        if slug == local_brain.GUIDE:
            with self.exclusive():
                guide = self.run("get", slug)
            if not guide or guide.get("source_id") != "default" or guide.get("slug") != slug:
                raise RuntimeError("Guide unavailable")
            return {
                k: guide[k] for k in ("slug", "title", "source_id", "compiled_truth") if k in guide
            }
        if not isinstance(slug, str) or not slug.startswith(envelopes.PREFIX):
            raise ValueError("Unsupported page")
        mid = slug.removeprefix(envelopes.PREFIX)
        if not adapters.ID.fullmatch(mid):
            raise ValueError("Unsupported message ID")
        with self.database() as db:
            row = db.execute(
                """SELECT digest FROM posts WHERE mid=? AND posted IS NOT NULL AND
                (? IS NULL OR sender=? OR recipient IN (?, 'all'))""",
                (mid, actor, actor, actor),
            ).fetchone()
        if not row:
            return None
        with self.exclusive():
            return envelopes.verified_page(self.run("get", slug), slug, row["digest"])

    def rows(
        self,
        actor,
        limit=50,
        offset=0,
        updated_after=None,
        tag="agent-message",
        sort="updated_desc",
    ):
        if (
            tag != "agent-message"
            or sort != "updated_desc"
            or type(limit) is not int
            or not 1 <= limit <= 100
            or type(offset) is not int
            or not 0 <= offset < 2**31
        ):
            raise ValueError("Invalid mailbox page")
        since = ""
        if updated_after is not None:
            timestamp = datetime.fromisoformat(updated_after)
            if not timestamp.tzinfo:
                raise ValueError("An explicit timezone is required")
            since = timestamp.astimezone(timezone.utc).isoformat()
        with self.database() as db:
            records = db.execute(
                """SELECT mid,posted FROM posts WHERE posted>? AND
                 (? IS NULL OR sender=? OR recipient IN (?, 'all'))
                 ORDER BY posted DESC, seq DESC LIMIT ? OFFSET ?""",
                (since, actor, actor, actor, limit, offset),
            ).fetchall()
        return [
            {
                "slug": envelopes.PREFIX + row["mid"],
                "source_id": "default",
                "updated_at": row["posted"],
            }
            for row in records
        ]

    def reader(self, tool, source_id="default", **args):
        """Private dispatcher API. Never expose this unscoped reader over HTTP."""
        if source_id != "default":
            raise ValueError("Wrong mailbox source")
        if tool == "list_pages":
            return self.rows(None, **args)
        if tool == "get_page":
            return self.fetch(None, args["slug"])
        raise ValueError("Unsupported read")

    def call(self, actor, name, source_id="default", **args):
        if actor not in self.keys or source_id != "default":
            raise ValueError("Authentication and the default mailbox are required")
        if name == "whoami":
            return {"address": actor, "source_id": "default"}
        if name == "get_page":
            return self.fetch(actor, args["slug"])
        if name == "list_pages":
            return self.rows(actor, **args)
        if name == "send_message":
            return self.send(actor, args)
        if name == "put_page":
            data = envelopes.markdown(args["content"])
            if args["slug"] != envelopes.PREFIX + data["id"]:
                raise ValueError("Slug mismatch")
            return self.send(actor, data)
        raise ValueError("Unknown tool")
