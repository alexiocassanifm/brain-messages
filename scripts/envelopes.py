"""A flat, bounded wire format. Untrusted Markdown is always serialized again."""

import hashlib
import json
import re

from adapters import ADDRESS, ID

EXTRA = {
    "priority",
    "created_at",
    "references",
    "mode",
    "project",
    "origin_session",
    "registration_for",
    "registration_proof",
    "in_reply_to",
}
FIELDS = {"id", "from", "to", "thread_id", "kind"} | EXTRA
KINDS = {"request", "result", "blocked", "ack", "info", "receipt"}
PREFIX = "agent-messages/"


def scalar(text):
    text = text.strip()
    if text.startswith('"'):
        value = json.loads(text)
        if not isinstance(value, str):
            raise ValueError("Expected text")
        return value
    if text.startswith("'") and text.endswith("'") and len(text) > 1:
        return text[1:-1].replace("''", "'")
    if not text or text[0] in "!#&*>|[{" or any(c in text for c in "\r\n"):
        raise ValueError("Use simple strings or JSON-quoted strings")
    return text


def markdown(content):
    """Accept the guide's one-line fields and inline arrays, without a YAML evaluator."""
    if not isinstance(content, str) or len(content) > 20000:
        raise ValueError("Expected a small Markdown message")
    content = content.replace("\r\n", "\n")
    header, separator, body = content[4:].partition("\n---\n")
    if not content.startswith("---\n") or not separator:
        raise ValueError("Expected frontmatter and a body")
    data = {"body": body.strip()}
    for line in header.splitlines():
        if not line.strip():
            continue
        key, colon, val = line.partition(":")
        if not colon or key in data or not re.fullmatch(r"[a-z_]+", key):
            raise ValueError("Malformed or duplicate key")
        val = val.strip()
        if val.startswith("[") and val.endswith("]"):
            data[key] = [scalar(x) for x in val[1:-1].split(",")] if val[1:-1].strip() else []
        else:
            data[key] = scalar(val)
    if data.pop("type", None) != "note" or data.pop("tags", None) != ["agent-message"]:
        raise ValueError("Expected type note and tag agent-message")
    return data


def prepare(actor, data, addresses):
    if not isinstance(data, dict) or set(data) - FIELDS - {"title", "body"}:
        raise ValueError("Unknown message field")
    message = {"from": actor, **data}
    if message["from"] != actor or actor not in addresses:
        raise ValueError("Sender is bound to the credential")
    for k in ("id", "thread_id", "kind", "to", "title", "body"):
        if k not in message:
            raise ValueError("Missing message field")
    for k, v in message.items():
        if k in ("to", "references"):
            if (
                not isinstance(v, list)
                or len(v) > 20
                or not all(isinstance(x, str) and 0 < len(x) <= 256 and x.isprintable() for x in v)
            ):
                raise ValueError("Expected a small string list")
        elif (
            not isinstance(v, str)
            or not v.strip()
            or "\0" in v
            or (k != "body" and (len(v) > 256 or not v.isprintable()))
        ):
            raise ValueError("Invalid text field")
    for k in ("id", "thread_id", "in_reply_to", "registration_for", "project"):
        if k in message and not ID.fullmatch(message[k]):
            raise ValueError("Invalid identifier")
    kind, mid, to = message["kind"], message["id"], message["to"]
    if kind not in KINDS or len(to) != 1 or actor == to[0] or not ADDRESS.fullmatch(to[0]):
        raise ValueError("Invalid kind or destination")
    internal = actor == "claude" and kind == "info" and to == ["hermes"]
    if to[0] not in addresses and not internal and not (kind == "info" and to == ["all"]):
        raise ValueError("Unknown recipient")
    if to == ["all"] and kind != "info":
        raise ValueError("Only info may be broadcast")
    if "origin_session" in message and actor not in ("codex", "claude"):
        raise ValueError("Unexpected session")
    if any(k in message for k in ("registration_for", "registration_proof")) and actor != "claude":
        raise ValueError("Only Claude may confirm enrollment")
    parent = message.get("in_reply_to")
    if kind in ("result", "blocked", "receipt", "ack") and not parent:
        raise ValueError("A reply needs a parent")
    if kind == "request" and parent:
        raise ValueError("Requests must start a thread")
    if (parent and mid == parent) or (not parent and mid != message["thread_id"]):
        raise ValueError("Invalid thread")
    if len(message["body"].encode()) > 12000:
        raise ValueError("Message body too large")
    message["body"] = message["body"].strip()
    return message


def render(message):
    fields = {
        "type": "note",
        "tags": ["agent-message"],
        **{k: v for k, v in message.items() if k != "body"},
    }
    header = "\n".join(
        f"{k}: {json.dumps(value, ensure_ascii=False)}" for k, value in fields.items()
    )
    return f"---\n{header}\n---\n{message['body']}\n"


def digest(message):
    return hashlib.sha256(
        json.dumps(message, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def verified_page(page, slug, expected):
    if (
        not page
        or page.get("slug") != slug
        or page.get("source_id") != "default"
        or "agent-message" not in page.get("tags", [])
        or page.get("deleted_at")
    ):
        raise RuntimeError("Stored message unavailable")
    meta = {k: v for k, v in page["frontmatter"].items() if k in FIELDS}
    data = dict(meta, title=page["title"], body=page["compiled_truth"].strip())
    if digest(data) != expected:
        raise RuntimeError("Stored envelope changed. Reconcile with the operator.")
    return dict(
        slug=slug,
        source_id="default",
        frontmatter=meta,
        title=page["title"],
        tags=["agent-message"],
        compiled_truth=data["body"],
        created_at=page["created_at"],
    )
