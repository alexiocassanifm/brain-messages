"""Run a real dispatcher with synthetic mailbox pages and in-process endpoints."""

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
import hashlib
from io import StringIO
import json
from pathlib import Path
import re
import tempfile

import agent_dispatch as app


class Mailbox:
    """The subset of GBrain reads needed by a dispatcher, newest page first."""

    def __init__(self):
        self.pages = {}
        self.list_calls = 0
        self.get_calls = 0

    def add(self, mid, sender, target, kind, **fields):
        stamp = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=len(self.pages))
        meta = {"id": mid, "from": sender, "to": [target], "kind": kind, "thread_id": mid, **fields}
        slug = "agent-messages/" + mid
        self.pages[slug] = dict(
            slug=slug,
            source_id="default",
            frontmatter=meta,
            updated_at=stamp.isoformat(),
            created_at=stamp.isoformat(),
        )

    def __call__(self, tool, **args):
        if tool == "list_pages":
            self.list_calls += 1
            rows = list(reversed(self.pages.values()))
            if args.get("updated_after"):
                since = datetime.fromisoformat(args["updated_after"])
                rows = [r for r in rows if datetime.fromisoformat(r["updated_at"]) > since]
            start = args["offset"]
            return rows[start : start + args["limit"]]
        if tool == "get_page":
            self.get_calls += 1
            return self.pages[args["slug"]]
        raise RuntimeError("Unexpected demo operation")


def simulate(root):
    mail = Mailbox()
    config = {
        "reader": "cli",
        "cloud": True,
        app.GROK: {"url": "https://api2.cursor.sh/demo", "key": "demo"},
    }
    sessions = {"session_" + label * 24: label.upper() for label in "ab"}
    notifications, returns, verified, steps = [], [], set(), []

    def tick(*args):
        # Reopen the private journal for every cycle just like a scheduler does.
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            app.main(
                list(args),
                root=root,
                mailbox=mail,
                webhook=webhook,
                cloud=cloud,
                configuration=config,
            )

    def webhook(target, mid, config):
        if target != app.GROK:
            raise RuntimeError("Unexpected demo destination")
        notifications.append(mid)
        steps.append(f"Hermes    -> Grok          {mid}   webhook accepted")

    def cloud(session, prompt):
        chat = sessions[session]
        request = "ask-" + chat.lower()
        if "routing check" in prompt:
            if f"sent request {request} from" not in prompt:
                raise RuntimeError("Origin verification went to the wrong chat")
            challenge = re.search(r"([0-9a-f]{32}):<origin_session>", prompt)
            if not challenge:
                raise RuntimeError("No private origin challenge")
            proof = hashlib.sha256(f"{challenge[1]}:{session}".encode()).hexdigest()
            mail.add(
                "proof-" + chat.lower(),
                app.CLAUDE,
                "hermes",
                "info",
                registration_for=request,
                origin_session=session,
                registration_proof=proof,
                in_reply_to=request,
                thread_id=request,
            )
            verified.add(chat)
            return
        delivery = re.search(r"request ([\w-]+)\. Read default:agent-messages/([\w-]+)", prompt)
        if not delivery or delivery[1] != request:
            raise RuntimeError("Reply was routed to the wrong chat")
        returns.append(dict(chat=chat, request=request, reply=delivery[2]))
        steps.append(f"Hermes    -> Claude {chat}      {delivery[2]} matches {request}")

    tick("--initialize")
    for session, chat in sessions.items():
        mid = "ask-" + chat.lower()
        mail.add(mid, app.CLAUDE, app.GROK, "request", origin_session=session)
        steps.append(f"Claude {chat}  -> GBrain        {mid}   request for Grok")
    for _ in range(3):
        tick()
    if verified != {"A", "B"}:
        raise RuntimeError("Missing origin verification")
    steps.append("Hermes    -> Journal       A and B verified, state reopened")
    for key in ("b", "a"):
        parent = "ask-" + key
        mail.add(
            "reply-" + key, app.GROK, app.CLAUDE, "result", thread_id=parent, in_reply_to=parent
        )
        steps.append(f"Grok      -> GBrain        reply-{key} for {parent}")
        tick()
    mail.add("duplicate-b", app.GROK, app.CLAUDE, "result", thread_id="ask-b", in_reply_to="ask-b")
    tick()
    tick()
    if notifications != ["ask-a", "ask-b"] or returns != [
        dict(chat=k.upper(), request="ask-" + k, reply="reply-" + k) for k in ("b", "a")
    ]:
        raise RuntimeError("Demo delivery verification failed")
    steps.append("Grok      -> GBrain        duplicate for B ignored")
    return dict(
        mode="simulation", verified=True, steps=steps, notifications=notifications, returns=returns
    )


def show(step=False, as_json=False):
    with tempfile.TemporaryDirectory() as tmp:
        result = simulate(Path(tmp))
    if as_json:
        print(json.dumps(result))
        return
    print("Brain Messages  /  Offline simulation  /  no network or credentials\n")
    for i, line in enumerate(result["steps"], 1):
        if step:
            input("Press Enter for the next event ")
        print(f"  {i:02}   {line}")
    print("\n  2/2 replies to the original chats. No duplicate follow-up.")
