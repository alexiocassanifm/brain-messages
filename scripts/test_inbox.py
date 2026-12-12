"""Offline checks for a fresh mailbox and endpoint validation."""

import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import agent_dispatch as app

with tempfile.TemporaryDirectory() as state, patch.object(app, "ROOT", Path(state)):
    (app.ROOT / "credentials.json").write_text("{}")
    (app.ROOT / "credentials.json").chmod(0o600)
    with (
        patch.object(app, "reader", return_value=None),
        patch.dict(app.brain, message_rows=lambda call, since: []),
        patch.object(sys, "argv", ["dispatcher", "--initialize"]),
    ):
        app.main()
        sys.argv.pop()
        app.main()
        sys.argv.append("--initialize")
        try:
            app.main()
        except RuntimeError as error:
            assert "already initialized" in str(error)
        else:
            raise AssertionError("Reinitialization should fail")
    with sqlite3.connect(app.ROOT / "mail.sqlite") as db:
        assert db.execute("SELECT COUNT(*) FROM mail").fetchone() == (0,)

for url in (
    "http://example.org/mcp",
    "https://user@example.org/mcp",
    "https://example.org/mcp?x=1",
):
    with patch.dict(os.environ, BRAIN_MCP_URL=url):
        try:
            app.brain["endpoint"]()
        except ValueError:
            continue
        raise AssertionError("Unsafe endpoint accepted")
with patch.dict(os.environ, BRAIN_MCP_URL="https://example.org/mcp"):
    assert app.brain["endpoint"]() == "https://example.org/mcp"
print("PASS: empty mailbox, repeated initialization and endpoint validation")
