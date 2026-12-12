"""Read the Codex inbox through a configured gbrain MCP endpoint."""

import json
import os
import urllib.request
from urllib.parse import urlsplit


def endpoint(url=None):
    url = url if url is not None else os.environ.get("BRAIN_MCP_URL", "")
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username is not None
        or parts.query
        or parts.fragment
        or not parts.path.endswith("/mcp")
    ):
        raise ValueError("Expected an HTTPS MCP endpoint ending in /mcp")
    return url


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def connect():
    return connect_mcp("Bearer " + os.environ["BRAIN_READ_TOKEN"])


def connect_mcp(authorization, url=None):
    headers = {
        "Authorization": authorization,
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    opener = urllib.request.build_opener(NoRedirect)
    sequence = 0

    def rpc(method, params, notify=False):
        nonlocal sequence
        sequence += 1
        body = dict(jsonrpc="2.0", method=method, params=params)
        if not notify:
            body["id"] = sequence
        request = urllib.request.Request(endpoint(url), json.dumps(body).encode(), headers)
        with opener.open(request, timeout=20) as response:
            session = response.headers.get("Mcp-Session-Id")
            if session:
                headers["Mcp-Session-Id"] = session
            if notify:
                return
            if response.headers.get_content_type() == "text/event-stream":
                for line in response:
                    if line.startswith(b"data:"):
                        event = json.loads(line[5:])
                        if event.get("id") == sequence:
                            return event["result"]
                raise RuntimeError("Incomplete MCP response")
            return json.load(response)["result"]

    init = rpc(
        "initialize",
        dict(
            protocolVersion="2025-03-26",
            capabilities={},
            clientInfo=dict(name="agent-inbox", version="1"),
        ),
    )
    headers["MCP-Protocol-Version"] = init["protocolVersion"]
    rpc("notifications/initialized", {}, notify=True)

    def call(name, **arguments):
        result = rpc("tools/call", dict(name=name, arguments=arguments))
        if result.get("isError"):
            raise RuntimeError(f"gbrain {name} failed")
        value = json.loads(result["content"][0]["text"])
        if isinstance(value, dict) and "error" in value:
            raise RuntimeError(f"gbrain {name} reported an error")
        return value

    return call


def message_rows(call, updated_after=None):
    seen = set()
    offset = 0
    options = {"updated_after": updated_after} if updated_after else {}
    while True:
        rows = call(
            "list_pages",
            source_id="default",
            tag="agent-message",
            sort="updated_desc",
            limit=50,
            offset=offset,
            **options,
        )
        if isinstance(rows, dict):
            rows = rows.get("pages", rows.get("items"))
        if not isinstance(rows, list):
            raise ValueError("Unexpected list_pages result")
        if not rows:
            return
        before = len(seen)
        offset += len(rows)
        for row in rows:
            slug = row["slug"]
            if slug in seen:
                continue
            seen.add(slug)
            if slug.startswith("agent-messages/"):
                yield row
        if before == len(seen):
            raise RuntimeError("Mailbox pagination did not advance. Check offset support.")


def message_slugs(call):
    for row in message_rows(call):
        yield row["slug"]


def message_page(call, slug):
    page = call("get_page", slug=slug, source_id="default")
    meta = page["frontmatter"]
    if page["source_id"] != "default" or slug != "agent-messages/" + meta["id"]:
        raise ValueError(f"Check message identity at {slug}")
    if not isinstance(meta["to"], list):
        raise ValueError(f"Expected recipient list at {slug}")
    return page


def inbox(call):
    for slug in message_slugs(call):
        page = message_page(call, slug)
        meta = page["frontmatter"]
        if meta["from"] == "codex" or {"codex", "all"}.intersection(meta["to"]):
            yield dict(
                received_at=page["created_at"],
                envelope=meta,
                subject=page["title"],
                body=page["compiled_truth"],
            )


if __name__ == "__main__":
    messages = sorted(inbox(connect()), key=lambda message: message["received_at"])
    print(json.dumps(messages, indent=2, ensure_ascii=False))
