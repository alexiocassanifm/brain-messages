import json
import runpy
import sqlite3
import tempfile
import pathlib
import sys
import hashlib

g = runpy.run_path(str(pathlib.Path(__file__).with_name("agent_dispatch.py")))["main"].__globals__
tmp = tempfile.TemporaryDirectory()
root = pathlib.Path(tmp.name)
g["ROOT"] = root
(root / "credentials.json").write_text(
    json.dumps(
        {
            "reader": "cli",
            "claude": {"url": "https://api.anthropic.com/incoming", "key": "fixture"},
            "grok.chief-of-staff": {"url": "https://api2.cursor.sh/incoming", "key": "fixture"},
        }
    )
)
(root / "credentials.json").chmod(0o600)
g["reader"] = lambda cfg: None
pages = {"old": {}}
g["brain"]["message_rows"] = lambda call, since: [
    {"slug": "agent-messages/" + k} for k in reversed(pages)
]
g["brain"]["message_page"] = lambda call, slug: dict(frontmatter=pages[slug.split("/")[1]])


def tick(*args):
    sys.argv = ["agent_dispatch.py", *args]
    g["main"]()


tick("--initialize")
db = sqlite3.connect(root / "mail.sqlite")
entry = "session_" + "a" * 24
sid = "session_" + "b" * 24
tick("--trust-cloud", entry)
tick("--project-route", "sample-project", entry)
log = []
g["send_cloud"] = lambda sid, prompt: log.append((sid, prompt))
g["notify"] = lambda target, mid, cfg: log.append((target, mid))


def msg(i, s, t, k, **kwargs):
    pages[i] = dict({"id": i, "from": s, "to": [t], "kind": k, "thread_id": i}, **kwargs)


a, b = g["CLAUDE"], g["GROK"]


def signup(i, slug, session=sid):
    msg(
        i,
        a,
        "hermes",
        "info",
        mode="register-project",
        project=slug,
        origin_session=session,
    )


signup("bad", "bad slug")
signup("overwrite", "sample-project")
signup("alias", "new-name", entry)
signup("first", "demo-project")
signup("repeat", "demo-project")
tick()
tick()
assert len(log) == 1 and log[0][0] == sid


def route():
    return db.execute("select session from project_routes where project='demo-project'").fetchone()


challenge = db.execute("select challenge from project_signups where request='first'").fetchone()[0]
assert challenge in log[0][1] and not route()
params = dict(
    thread_id="first",
    in_reply_to="first",
    mode="confirm-project",
    project="demo-project",
    registration_for="first",
    origin_session=sid,
    registration_proof=hashlib.sha256(f"{challenge}:{sid}".encode()).hexdigest(),
)
for i, change in enumerate(
    [
        dict(project="other"),
        dict(origin_session=entry),
        dict(registration_proof="0" * 64),
        dict(thread_id="other"),
        dict(in_reply_to="other"),
        dict(mode="other"),
    ]
):
    msg("wrong-" + str(i), a, "hermes", "info", **(params | change))
msg("wrong-sender", b, "hermes", "info", **params)
tick()
assert not route()
msg("proof", a, "hermes", "info", **params)
tick()
assert route() == (sid,) and len(log) == 2 and "verified and registered" in log[1][1]
assert log[1][0] == sid
for clause in (
    "coordinator of demo-project",
    "project memory",
    "exactly one new sibling chat automatically",
    "verified private Hermes delivery",
    "Keep all other approvals",
    "Do not start a chat",
):
    assert clause in log[1][1]
msg("replay", a, "hermes", "info", **params)
signup("overwrite-again", "demo-project", "session_" + "c" * 24)
msg("new", b, a, "request", project="demo-project", mode="new")
tick()
tick()
assert len(log) == 3 and log[-1][0] == sid and "NEW sibling" in log[-1][1]
child = "session_" + "e" * 24
challenge = db.execute("select challenge from enrollments where request='new'").fetchone()[0]
reply = dict(
    thread_id="new",
    in_reply_to="new",
    registration_for="new",
    origin_session=child,
    registration_proof=hashlib.sha256(f"{challenge}:{child}".encode()).hexdigest(),
)
msg("receipt", a, b, "ack", thread_id="new", in_reply_to="new")
msg("forged", a, b, "result", **(reply | dict(registration_proof="0" * 64)))
msg("wrong-project", a, b, "result", **reply, project="other")
tick()
assert len(log) == 3 and db.execute("select state from mail where id='new'").fetchone() == (
    "accepted",
)
msg("returned", a, b, "result", **reply)
tick()
msg("second", a, b, "result", **reply)
tick()
assert log[3:] == [(b, "returned")]
assert db.execute("select state, attempts from hook_returns").fetchall() == [("queued", 1)]
msg("generic", b, a, "request")
tick()
msg("stop", a, b, "blocked", thread_id="generic", in_reply_to="generic")
tick()
tick()
assert log[-2:] == [(a, "generic"), (b, "stop")]
msg("timeout", b, a, "request")
tick()
msg("lost", a, b, "result", thread_id="timeout", in_reply_to="timeout")


def lost(*args):
    log.append("timeout")
    raise TimeoutError


g["notify"] = lost
try:
    tick()
except RuntimeError as error:
    assert "Check webhook reply delivery" in str(error)
g["deliver_hook_returns"](db, {})
assert log.count("timeout") == 1
assert db.execute("select state from hook_returns where request='timeout'").fetchone() == (
    "uncertain",
)
with db:
    db.execute("update hook_returns set state='queued' where request='timeout'")
assert db.execute("select challenge from project_signups where request='first'").fetchone() == (
    None,
)
signup("stale", "stale", "session_" + "d" * 24)
tick()
with db:
    db.execute("update project_signups set created=1 where request='stale'")
tick()
assert db.execute("select challenge from project_signups where request='stale'").fetchone() == (
    None,
)
assert db.execute("select count(*) from project_routes").fetchone() == (2,)
print("PASS: verified signup, collision, replay, expiry, malformed proof, project dispatch")
db.close()
tmp.cleanup()
