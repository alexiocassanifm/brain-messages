"""Command line entry point for Brain Messages."""

import argparse
import getpass
import os
import sqlite3
import subprocess
import sys
import shutil

import agent_dispatch as app
import operations
import adapters
import settings
import local_brain as local


def discover():
    for binary in ("gbrain", "claude", "codex", "hermes", "openclaw"):
        state = "available" if shutil.which(binary) else "not found"
        print(f"{binary:<12}  {state}")
    print("Presence on PATH does not grant access or verify authentication.")


def mailbox_reader(config):
    if config is not None and config.get("reader") == "gateway":
        import gateway

        local.require_store(app.ROOT)
        if not (app.ROOT / "gateway.sqlite").is_file():
            raise RuntimeError("Run setup --gateway first.")
        return gateway.Mailbox(app.ROOT, config).reader
    return app.reader(config) if config is not None else local.call


def doctor():
    root = app.ROOT
    config = settings.load(root) if settings.configured(root) else None
    call = mailbox_reader(config)
    if call is local.call:
        guide = local.read_guide()
    else:
        guide = call("get_page", source_id="default", slug=local.GUIDE)
    if not guide or guide.get("source_id") != "default" or guide.get("slug") != local.GUIDE:
        raise RuntimeError("Guide missing or wrong source. Check the default source and setup.")
    rows = call(
        "list_pages",
        source_id="default",
        tag="agent-message",
        sort="updated_desc",
        limit=1,
        offset=0,
    )
    if not isinstance(rows, (list, dict)):
        raise RuntimeError("Mailbox listing failed.")
    print("Guide readable. Mailbox listing accessible.")
    if not config:
        print("Mailbox only. Automatic delivery is optional.")
        return
    print(f"Configured adapters: {len(adapters.hooks(config))}. No webhook called.")
    with operations.database(root) as db:
        print("Delivery history initialized.")
        if operations.status(db)["attention"]:
            raise RuntimeError("Delivery needs attention. Inspect status and trace.")
    if adapters.cloud_enabled(config) and not os.access(app.claude_path(), os.X_OK):
        print("Optional Claude cloud CLI missing. See docs/adapters.md for project chats.")


def setup(args):
    discover()
    if args.dry_run:
        profile = "isolated gateway" if args.gateway else "existing GBrain CLI, default source"
        print(f"Preview: {profile}. No guide, settings or provider calls.")
        return
    root = app.ROOT
    if args.gateway:
        if not settings.configured(root):
            settings.provision(root, "claude,grok.chief-of-staff")
        if settings.load(root).get("reader") != "gateway":
            raise ValueError("Choose a new BRAIN_STATE_DIR for this gateway")
        local.initialize(root)
        if not (root / "mail.sqlite").is_file():
            dispatch(True)
        doctor()
        print("Start the private endpoint with ./brain-messages serve")
    else:
        if settings.configured(root) and settings.load(root).get("reader") != "cli":
            raise ValueError("A different reader is configured. Check agents before setup.")
        local.setup()
        if args.connect:
            configure(cloud=args.cloud)
        doctor()


def configure(only=None, cloud=False):
    if settings.configured(app.ROOT):
        raise RuntimeError("Settings already exist. Edit them privately. Use init to resume.")
    if not local.read_guide():
        raise RuntimeError("Run ./brain-messages setup first.")
    if not sys.stdin.isatty():
        raise RuntimeError("Use an interactive terminal for hidden credential entry.")
    config = {"reader": "cli", "cloud": cloud}
    print("Use webhooks from your own routines. Input is hidden. No webhook will be sent.")
    for target, host in app.HOSTS.items():
        if only and target != only:
            continue
        url = getpass.getpass(f"{target} URL ({host}): ").strip()
        key = getpass.getpass(f"{target} bearer key (without Bearer): ").strip()
        adapters.validate_hook(target, {"url": url, "key": key})
        config[target] = {"url": url, "key": key}
    settings.write(app.ROOT, config)
    print("Saved private settings. Recording existing messages as history.")
    if not (app.ROOT / "mail.sqlite").exists():
        dispatch(True)
    print("Run ./brain-messages doctor before starting ./brain-messages serve.")


def dispatch(init=False):
    app.main(["--initialize"] if init else [])


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(
        prog="brain-messages", description="A shared inbox for gbrain agents"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name, summary in (
        ("setup", "Install the shared guide if missing and verify access"),
        ("doctor", "Check the local mailbox without contacting agents"),
        ("demo", "Run a simulated round trip offline"),
        ("cloud-login", "Sign in to Claude Code using a separate private service home"),
        ("cloud-status", "Check Claude Code authentication without sending chat messages"),
        ("configure", "Configure webhook delivery and initialize history"),
        ("keys", "Create private keys for a fresh gateway"),
        ("serve", "Run one continuous dispatcher with health and wake endpoints"),
        ("init", "Record existing messages as history without delivery"),
        ("tick", "Process one delivery cycle, including outgoing notifications"),
        ("status", "Show journal counts and deliveries needing review"),
        ("agents", "List configured adapters and registered project slugs"),
        ("inbox", "List indexed message headers for an address"),
        ("trace", "Trace a request or its reply without printing its content"),
        ("retry", "Requeue a failed or uncertain send after reconciliation"),
    ):
        child = sub.add_parser(name, help=summary)
        if name in ("configure", "setup"):
            child.add_argument(
                "--cloud",
                action="store_true",
                help="Enable approved Claude cloud sessions in the webhook wizard",
            )
        if name == "setup":
            child.add_argument(
                "--dry-run", action="store_true", help="Discover binaries without writes or calls"
            )
            setup_mode = child.add_mutually_exclusive_group()
            setup_mode.add_argument(
                "--gateway", action="store_true", help="Use a new private PGLite store"
            )
            setup_mode.add_argument(
                "--connect", action="store_true", help="Open the private webhook wizard"
            )
        if name == "keys":
            child.add_argument(
                "--agents", default="claude,grok.chief-of-staff", help="Comma-separated addresses"
            )
        if name == "configure":
            child.add_argument(
                "--only", choices=tuple(app.HOSTS), help="Configure just this webhook"
            )
        if name == "serve":
            child.add_argument(
                "--bootstrap", action="store_true", help="Prepare an isolated hosted profile"
            )
            child.add_argument(
                "--bind", default="127.0.0.1", help="Bind locally unless behind a private proxy"
            )
            child.add_argument("--port", type=int, default=os.environ.get("PORT", "8080"))
        if name in ("status", "agents", "inbox", "trace", "retry"):
            child.add_argument("--json", action="store_true")
        if name in ("trace", "retry"):
            child.add_argument("id", help="Message ID")
        if name == "retry":
            child.add_argument(
                "--confirm-not-delivered",
                action="store_true",
                help="I checked delivery at the provider and in the recipient chat",
            )
        if name == "inbox":
            child.add_argument("--for", dest="address", default="codex")
            child.add_argument(
                "--live", action="store_true", help="Read current headers directly from the mailbox"
            )
            child.add_argument("--limit", type=int, default=25)
        if name == "tick":
            child.add_argument(
                "--reconcile", action="store_true", help="Scan all pages for missed IDs"
            )
        if name == "demo":
            view = child.add_mutually_exclusive_group()
            view.add_argument("--json", action="store_true", help="Print machine-readable receipts")
            view.add_argument("--step", action="store_true", help="Press Enter at each step")
    args = parser.parse_args()
    cmd = args.cmd
    if cmd == "demo":
        import demo

        demo.show(step=args.step, as_json=args.json)
    elif cmd == "setup":
        if args.cloud and not args.connect:
            parser.error(
                "Use setup --connect --cloud or edit private settings for an existing profile."
            )
        setup(args)
    elif cmd in ("cloud-login", "cloud-status"):
        app.cloud_auth(login=cmd == "cloud-login")
    elif cmd == "keys":
        settings.provision(app.ROOT, args.agents)
    elif cmd == "configure":
        configure(args.only, cloud=args.cloud)
    elif cmd == "serve":
        import service

        if args.bootstrap:
            service.bootstrap(app.ROOT)
        service.serve(app.ROOT, args.bind, args.port)
    elif cmd == "agents":
        operations.display(operations.agents(app.ROOT), args.json)
    elif cmd == "retry":
        operations.display(
            operations.retry(app.ROOT, args.id, args.confirm_not_delivered), args.json
        )
    elif cmd == "inbox" and args.live:
        config = settings.load(app.ROOT) if settings.configured(app.ROOT) else None
        operations.display(
            operations.live_inbox(mailbox_reader(config), args.address, args.limit), args.json
        )
    elif cmd in ("status", "trace", "inbox"):
        with operations.database(app.ROOT) as db:
            if cmd == "status":
                data = operations.status(db)
            elif cmd == "trace":
                data = operations.trace(db, args.id)
            else:
                data = operations.inbox(db, args.address, args.limit)
        operations.display(data, args.json)
    elif cmd == "tick" and args.reconcile:
        app.main(["--reconcile"])
    elif cmd in ("tick", "init"):
        dispatch(cmd == "init")
    else:
        doctor()


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("Cancelled.")
    except (
        RuntimeError,
        ValueError,
        KeyError,
        OSError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ) as error:
        sys.exit(
            str(error)
            if isinstance(error, (RuntimeError, ValueError))
            else f"{type(error).__name__}. Check gbrain access and private settings in BRAIN_STATE_DIR."
        )
