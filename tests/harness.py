"""Temporary dispatcher state and synthetic endpoints. No external credentials."""

from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import os
import subprocess
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
import agent_dispatch as app
from demo import Mailbox


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.mail = Mailbox()
        self.hooks, self.chats = [], []
        self.config = {
            "reader": "cli",
            app.GROK: {"url": "https://api2.cursor.sh/incoming", "key": "fixture"},
            app.CLAUDE: {"url": "https://api.anthropic.com/incoming", "key": "fixture"},
        }
        self.save()

    def command(self, *args, ok=True, env=None):
        opts = dict(
            HOME=str(self.root),
            BRAIN_STATE_DIR=str(self.root),
            PATH=os.environ["PATH"],
            PYTHONDONTWRITEBYTECODE="1",
        )
        opts.update(env or {})
        res = subprocess.run(
            [BASE / "brain-messages", *args],
            env=opts,
            cwd=self.root,
            text=True,
            capture_output=True,
            timeout=15,
        )
        self.assertNotIn("fixture", res.stdout + res.stderr)
        self.assertNotIn("session_", res.stdout + res.stderr)
        if ok:
            self.assertEqual(res.returncode, 0, res.stderr)
        else:
            self.assertNotEqual(res.returncode, 0)
        return res.stdout if ok else res.stderr

    def save(self):
        f = self.root / "credentials.json"
        f.write_text(json.dumps(self.config))
        f.chmod(0o600)

    def sql(self, stmt, *values):
        db = sqlite3.connect(self.root / "mail.sqlite")
        try:
            with db:
                return db.execute(stmt, values).fetchall()
        finally:
            db.close()

    def tick(self, *args, mailbox=None, webhook=None, cloud=None):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            app.main(
                list(args),
                root=self.root,
                mailbox=mailbox or self.mail,
                webhook=webhook or (lambda target, mid, config: self.hooks.append((target, mid))),
                cloud=cloud or (lambda session, prompt: self.chats.append((session, prompt))),
            )
        return output.getvalue()

    def initialize(self):
        self.tick("--initialize")

    def ask(self, mid="req", sender="codex", target=app.GROK, **fields):
        self.mail.add(mid, sender, target, "request", **fields)

    def reply(self, rid="reply", mid="req", sender=app.GROK, target="codex", **fields):
        self.mail.add(rid, sender, target, "result", thread_id=mid, in_reply_to=mid, **fields)
