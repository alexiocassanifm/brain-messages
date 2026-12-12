"""Provider-free smoke test against an isolated, installed GBrain CLI."""

import json
import os
from pathlib import Path
import subprocess
import tempfile

import agent_dispatch as app
import gateway
import settings


def main():
    cli = str(Path(__file__).resolve().parents[1] / "brain-messages")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()

        def command(*args):
            result = subprocess.run(
                [cli, *args],
                cwd=root,
                env={
                    "PATH": os.environ["PATH"],
                    "BRAIN_STATE_DIR": tmp,
                    "HOME": tmp,
                    "PYTHONDONTWRITEBYTECODE": "1",
                },
                capture_output=True,
                text=True,
                timeout=240,
            )
            if result.returncode:
                raise RuntimeError(f"{args[0]} failed: {result.stderr[:250]}")
            return result.stdout

        command("keys", "--agents", "claude,grok.chief-of-staff,codex")
        command("setup", "--gateway")
        command("setup", "--gateway")
        command("doctor")
        appconfig = settings.load(root)
        appconfig.update(
            cloud=True, hooks={app.GROK: {"url": "https://api2.cursor.sh/sample", "key": "sample"}}
        )
        box = gateway.Mailbox(root, appconfig)
        guide = box.call("codex", "get_page", slug="guides/agent-messages")
        assert "agent-messages" in guide["compiled_truth"]
        result, calls = [], []

        def tick(*args):
            app.main(
                list(args),
                root=root,
                mailbox=box.reader,
                configuration=appconfig,
                webhook=lambda *a: calls.append(a[:2]),
                cloud=lambda *a: result.append(a),
            )

        sid = "session_" + "c" * 24
        tick("--trust-cloud", sid)
        data = dict(
            id="sample-1",
            kind="request",
            thread_id="sample-1",
            title="Example",
            body="One line.\n\nSecond line.",
            to=[app.GROK],
            origin_session=sid,
        )
        box.call("claude", "send_message", **data)
        box.call("claude", "send_message", **data)
        assert not box.call("codex", "list_pages")
        assert len(box.call(app.GROK, "list_pages")) == 1
        tick()
        assert calls == [(app.GROK, "sample-1")]
        response = dict(
            id="sample-2",
            thread_id="sample-1",
            kind="result",
            in_reply_to="sample-1",
            to=["claude"],
            title="Sample result",
            body="A synthetic response.",
        )
        box.call(app.GROK, "send_message", **response)
        tick()
        tick()
        assert len(result) == 1 and result[0][0] == sid and "sample-2" in result[0][1]
        box.call(
            "claude",
            "send_message",
            id="sample-3",
            thread_id="sample-1",
            kind="receipt",
            in_reply_to="sample-2",
            to=[app.GROK],
            title="Receipt",
            body="Read.",
        )
        tick()
        assert json.loads(command("trace", "sample-1", "--json"))["receipt"] == "sample-3"
        assert len(result) == len(calls) == 1
        assert not (root / ".gbrain").exists()
        print("PASS: real isolated GBrain, scoped agents, one simulated return and read receipt")


if __name__ == "__main__":
    main()
