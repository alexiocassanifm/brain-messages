"""Integration test with an isolated PGLite brain. No live agent traffic."""

import hashlib
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch

import agent_dispatch as app
import cli
import local_brain as local

BASE = Path(__file__).resolve().parents[1]


def command(*args):
    return subprocess.run(args, text=True, capture_output=True, check=True, timeout=120).stdout


def test(home):
    command("gbrain", "init", "--pglite", "--db-only", "--non-interactive", "--json")
    assert (home / ".gbrain").is_dir()
    with patch.dict(os.environ, {"GBRAIN_RECIPES_DIR": str(BASE / "recipes")}):
        command("gbrain", "integrations", "test", str(BASE / "recipes/brain-messages.md"))
        recipe = command("gbrain", "integrations", "show", "brain-messages")
        assert "Brain Messages" in recipe and "./brain-messages demo" in recipe
    cli_path = str(BASE / "brain-messages")
    assert "Installed and verified" in command(cli_path, "setup")
    before = local.read_guide()["revision"]
    assert "Existing guide kept" in command(cli_path, "setup")
    assert before == local.read_guide()["revision"]
    assert "Mailbox only" in command(cli_path, "doctor")
    request = (BASE / "examples/request.md").read_text()
    local.run(
        "put", "agent-messages/history", content=request.replace("demo-request-001", "history")
    )
    live = command(cli_path, "inbox", "--for", "claude", "--live", "--json")
    assert "history" in live and "headlines" not in live
    assert not (app.ROOT / "mail.sqlite").exists()
    with (
        patch.object(sys.stdin, "isatty", return_value=True),
        patch.object(
            cli.getpass,
            "getpass",
            side_effect=[
                "https://api.anthropic.com/example",
                "fixture",
                "https://api2.cursor.sh/example",
                "fixture",
            ],
        ),
    ):
        cli.configure(cloud=True)
    assert (app.ROOT / "credentials.json").stat().st_mode & 0o777 == 0o600
    assert "Delivery history initialized" in command(cli_path, "doctor")
    assert subprocess.run([cli_path, "configure"], capture_output=True).returncode != 0
    sid = "session_" + "a" * 24
    child = "session_" + "b" * 24
    command(sys.executable, str(BASE / "scripts/agent_dispatch.py"), "--trust-cloud", sid)
    command(
        sys.executable,
        str(BASE / "scripts/agent_dispatch.py"),
        "--project-route",
        "demo-project",
        sid,
    )
    local.run("put", "agent-messages/demo-request-001", content=request)
    with patch.object(app, "send_cloud") as cloud, patch.object(app, "notify") as hook:
        cli.dispatch()
        cloud.assert_called_once()
        assert cloud.call_args.args[0] == sid
        hook.assert_not_called()
        with sqlite3.connect(app.ROOT / "mail.sqlite") as db:
            assert db.execute("SELECT state FROM mail WHERE id='history'").fetchone() == (
                "history",
            )
            (challenge,) = db.execute("SELECT challenge FROM enrollments").fetchone()
            proof = hashlib.sha256(f"{challenge}:{child}".encode()).hexdigest()
            local.run(
                "put",
                "agent-messages/demo-result",
                content=f"""---
type: note
title: Headline ideas
tags: [agent-message]
id: demo-result
thread_id: demo-request-001
in_reply_to: demo-request-001
kind: result
from: claude
to: [grok.chief-of-staff]
origin_session: {child}
registration_for: demo-request-001
registration_proof: "{proof}"
---
Three example headlines.
""",
            )
            cli.dispatch()
            cli.dispatch()
            hook.assert_called_once()
            assert hook.call_args.args[:2] == (app.GROK, "demo-result")
            cloud.assert_called_once()
            assert db.execute("SELECT state FROM mail WHERE id='demo-request-001'").fetchone() == (
                "answered",
            )
            assert db.execute("SELECT state, attempts FROM hook_returns").fetchall() == [
                ("queued", 1)
            ]
    print(
        "PASS: real gbrain, setup twice, private settings, baseline, project request, verified reply, no duplicate"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp).resolve()
        state = home / "state"
        env = dict(
            PATH=os.environ["PATH"],
            HOME=str(home),
            GBRAIN_HOME=str(home),
            GBRAIN_SOURCE="default",
            BRAIN_STATE_DIR=str(state),
            LANG="en_US.UTF-8",
        )
        with patch.dict(os.environ, env, clear=True), patch.object(app, "ROOT", state):
            os.chdir(home)
            test(home)
