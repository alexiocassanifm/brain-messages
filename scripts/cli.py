"""Command line entry point for Brain Messages."""
import argparse
import getpass
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import stat
from pathlib import Path
from urllib.parse import urlsplit

import agent_dispatch as app
import local_brain as local


def doctor():
    if not local.read_guide():
        raise RuntimeError("Guide missing. Run ./brain-messages setup.")
    print("Guide readable. Tagged messages:", sum(1 for _ in app.brain["message_slugs"](local.call)))
    if not (app.ROOT / "credentials.json").exists():
        print("Mailbox only. Automatic delivery is optional.")
        return
    path = app.ROOT / "credentials.json"
    if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode) or path.stat().st_mode & 0o077:
        raise RuntimeError("Use a private regular credentials.json file with permissions 0600.")
    config = json.loads(path.read_text())
    if config.get("reader") != "cli":
        raise RuntimeError("Remote configuration. Check the MCP reader as described in docs/adapters.md.")
    for target, host in app.HOSTS.items():
        hook = config[target]
        validate(hook["url"], hook["key"], host)
    print("Webhook settings present. No webhook called.")
    if not (app.ROOT / "mail.sqlite").is_file():
        raise RuntimeError("Delivery history missing. Run ./brain-messages init.")
    with sqlite3.connect((app.ROOT / "mail.sqlite").as_uri() + "?mode=ro", uri=True) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise RuntimeError("Delivery history is incomplete.")
        print("Delivery history initialized.")
    if not os.access(app.claude_path(), os.X_OK):
        print("Optional Claude cloud CLI missing. See docs/adapters.md for project chats.")


def validate(url, key, host):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.netloc != host or parsed.fragment or
            not parsed.path.strip("/") or not key or "REPLACE_ME" in url + key
            or any(c.isspace() for c in url + key)):
        raise ValueError(f"Expected a webhook URL on https://{host} and a nonempty key.")


def configure():
    if not local.read_guide():
        raise RuntimeError("Run ./brain-messages setup first.")
    path = app.ROOT / "credentials.json"
    if path.exists():
        raise RuntimeError(f"Settings already exist at {path}. Edit them privately. Use init to resume.")
    if not sys.stdin.isatty():
        raise RuntimeError("Use an interactive terminal for hidden credential entry.")
    config = {"reader": "cli"}
    print("Use webhooks from your own routines. Input is hidden. No webhook will be sent.")
    for target, host in app.HOSTS.items():
        url = getpass.getpass(f"{target} URL ({host}): ").strip()
        key = getpass.getpass(f"{target} bearer key (without Bearer): ").strip()
        validate(url, key, host)
        config[target] = {"url": url, "key": key}
    app.ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    if app.ROOT.stat().st_mode & 0o077:
        raise RuntimeError("Choose a private BRAIN_STATE_DIR with permissions 0700.")
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
        json.dump(config, f)
    print("Saved private settings. Recording existing messages as history.")
    if not (app.ROOT / "mail.sqlite").exists():
        dispatch(True)
    print("Run ./brain-messages doctor before scheduling ./brain-messages tick.")


def dispatch(init=False):
    sys.argv = ["agent_dispatch.py"] + (["--initialize"] if init else [])
    app.main()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="brain-messages", description="A shared inbox for gbrain agents")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name, summary in (
        ("setup", "Install the shared guide if missing and verify access"),
        ("doctor", "Check the local mailbox without contacting agents"),
        ("demo", "Run a simulated round trip offline"),
        ("configure", "Connect both agent webhooks and initialize delivery history"),
        ("init", "Record existing messages as history without delivery"),
        ("tick", "Process one delivery cycle, including outgoing notifications"),
    ):
        sub.add_parser(name, help=summary)
    cmd = parser.parse_args().cmd
    if cmd == "demo":
        test = Path(__file__).with_name("test_project_signup.py")
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, "-I", str(test)], cwd=tmp, capture_output=True)
            if result.returncode or b"PASS:" not in result.stdout:
                raise RuntimeError("Simulation failed. Run python3 scripts/test_project_signup.py for details.")
        print("Offline simulation passed. One new Claude chat, one verified reply, one Grok notification.")
    elif cmd in ("tick", "init"):
        dispatch(cmd == "init")
    else:
        {"setup": local.setup, "doctor": doctor, "configure": configure}[cmd]()


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("Cancelled.")
    except (RuntimeError, ValueError, KeyError, OSError, sqlite3.Error, subprocess.SubprocessError) as error:
        sys.exit(str(error) if isinstance(error, (RuntimeError, ValueError)) else
                 f"{type(error).__name__}. Check gbrain access and private settings in BRAIN_STATE_DIR.")
