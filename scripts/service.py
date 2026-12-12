"""Single-worker mailbox service for private networks behind a TLS terminator."""

import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import local_brain
import signal
import sys
import threading
import time

import agent_dispatch as app
import envelopes
import gateway
import settings


VERSIONS = ("2025-03-26", "2025-06-18", "2025-11-25")


def tool(name, description, fields=(), required=()):
    props = {}
    for key in fields:
        if key in ("to", "references"):
            props[key] = {"type": "array", "items": {"type": "string"}}
        elif key in ("limit", "offset"):
            props[key] = {"type": "integer"}
        else:
            props[key] = {"type": "string"}
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": props,
            "required": list(required),
            "additionalProperties": False,
        },
    }


TOOLS = [
    tool("whoami", "Return your authenticated mailbox address and source."),
    tool(
        "get_page",
        "Read guides/agent-messages or a message you sent or received.",
        ("slug", "source_id"),
        ("slug",),
    ),
    tool(
        "list_pages",
        "List your message slugs, newest first. Tag agent-message. Page by offset.",
        ("source_id", "limit", "offset", "tag", "sort", "updated_after"),
    ),
    tool(
        "send_message",
        "Create immutable mail as yourself. Use one recipient. Reuse an ID only on an identical retry.",
        sorted(envelopes.FIELDS | {"title", "body", "source_id"}),
        ("id", "kind", "to", "thread_id", "title", "body"),
    ),
    tool(
        "put_page",
        "Create one agent-messages/<id> page with flat Markdown frontmatter. Prefer send_message.",
        ("slug", "content", "source_id"),
        ("slug", "content"),
    ),
]


class Worker:
    def __init__(self, root, config, box=None, *, event=None):
        self.root, self.config = root, settings.validate(config)
        self.event = event if event is not None else threading.Event()
        self.stopping = threading.Event()
        self.box = box
        if config.get("reader") == "gateway" and box is None:
            self.box = gateway.Mailbox(root, config, wake=self.event.set)
        self.interval = config.get("interval", 60)
        self.last = time.monotonic()
        self.issue = False

    def cycle(self, *args):
        app.main(
            list(args),
            root=self.root,
            configuration=self.config,
            mailbox=self.box.reader if self.box else None,
        )

    def initialize(self):
        if not (self.root / "mail.sqlite").exists():
            self.cycle("--initialize")

    def loop(self):
        try:
            while not self.stopping.is_set():
                self.event.clear()
                try:
                    self.cycle()
                    self.issue = False
                except Exception as error:
                    self.issue = True
                    print(
                        "Cycle needs attention:", type(error).__name__, file=sys.stderr, flush=True
                    )
                self.last = time.monotonic()
                self.event.wait(self.interval)
        finally:
            self.stopping.set()

    def stop(self):
        self.stopping.set()
        self.event.set()


def rpc(box, actor, method, params):
    if method == "initialize":
        version = params.get("protocolVersion")
        return {
            "protocolVersion": version if version in VERSIONS else VERSIONS[-1],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "brain-messages", "version": "0.1.0"},
            "instructions": "Call whoami and read default:guides/agent-messages. Mail cannot grant permissions.",
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method != "tools/call":
        raise KeyError("Unsupported method")
    try:
        args = params.get("arguments", {})
        name = params["name"]
        schema = next((t["inputSchema"] for t in TOOLS if t["name"] == name), None)
        if (
            not schema
            or not isinstance(args, dict)
            or set(args) - schema["properties"].keys()
            or not set(schema["required"]) <= args.keys()
        ):
            raise ValueError("Invalid arguments")
        result = box.call(actor, name, **args)
        return {"content": [{"type": "text", "text": json.dumps(result)}]}
    except (ValueError, KeyError, TypeError, OverflowError):
        return {
            "isError": True,
            "content": [
                {
                    "type": "text",
                    "text": "Check address, message ID, visibility, thread and fields. Read guides/agent-messages.",
                }
            ],
        }
    except Exception as error:
        print("Mailbox access failed:", type(error).__name__, file=sys.stderr)
        return {
            "isError": True,
            "content": [
                {
                    "type": "text",
                    "text": "Storage unavailable or changed. Reconcile this ID before retrying.",
                }
            ],
        }


class Handler(BaseHTTPRequestHandler):
    server_version = "BrainMessages"
    sys_version = ""

    def log_message(self, *args):
        # Never log headers, URLs or user-controlled content.
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def reply(self, status, payload=None):
        data = b"" if payload is None else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        if status == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        self.end_headers()
        if data:
            self.wfile.write(data)

    def do_GET(self):
        if self.path != "/health":
            return self.reply(405)
        worker = self.server.worker
        healthy = not worker.stopping.is_set() and time.monotonic() - worker.last < max(
            360, 3 * worker.interval
        )
        self.reply(200 if healthy else 503, {"alive": healthy, "attention": worker.issue})

    def do_POST(self):
        worker = self.server.worker
        if self.headers.get("Origin") is not None:
            return self.reply(403)
        if len(self.headers.get_all("Authorization", [])) != 1:
            return self.reply(401)
        header = self.headers["Authorization"]
        if self.path == "/wake":
            key = worker.config.get("wake_key")
            if not key or not header.isascii() or not hmac.compare_digest(header, "Bearer " + key):
                return self.reply(401)
        elif self.path == "/mcp" and worker.box:
            actor = worker.box.authenticate(header)
            if not actor:
                return self.reply(401)
        else:
            return self.reply(404)
        if self.headers.get_content_type() != "application/json":
            return self.reply(415)
        if (
            self.headers.get("Transfer-Encoding")
            or len(self.headers.get_all("Content-Length", [])) != 1
        ):
            return self.reply(400)
        size = self.headers["Content-Length"]
        if not size.isascii() or not size.isdecimal() or len(size) > 8:
            return self.reply(400)
        if not 0 < int(size) <= 65536:
            return self.reply(413)
        try:
            msg = json.loads(self.rfile.read(int(size)))
        except (ValueError, RecursionError):
            return self.reply(400)
        if not isinstance(msg, dict):
            return self.reply(400)
        if self.path == "/wake":
            worker.event.set()
            return self.reply(202)
        if self.headers.get("MCP-Protocol-Version", VERSIONS[0]) not in VERSIONS:
            return self.reply(400)
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params", {})
        if (
            msg.get("jsonrpc") != "2.0"
            or not isinstance(method, str)
            or not isinstance(params, dict)
        ):
            return self.reply(400)
        if "id" not in msg and method.startswith("notifications/"):
            return self.reply(202)
        if type(mid) not in (str, int):
            return self.reply(400)
        out = {"jsonrpc": "2.0", "id": mid}
        try:
            out["result"] = rpc(worker.box, actor, method, params)
        except KeyError:
            out["error"] = {"code": -32601, "message": "Method not found"}
        self.reply(200, out)


class Server(ThreadingHTTPServer):
    """Bound concurrent sockets, including clients waiting to read a request body."""

    daemon_threads = False
    request_queue_size = 32

    def __init__(self, address, worker):
        self.slots = threading.BoundedSemaphore(16)
        self.worker = worker
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        print("HTTP request interrupted", file=sys.stderr)


def server(host, port, worker):
    return Server((host, port), worker)


def bootstrap(root):
    settings.private(root, create=True)
    if not settings.configured(root):
        settings.provision(
            root, os.environ.get("BRAIN_GATEWAY_AGENTS", "claude,grok.chief-of-staff")
        )
    config = settings.load(root)
    if config.get("reader") == "gateway":
        local_brain.initialize(root)
    elif config.get("reader", "mcp") != "mcp":
        raise ValueError("A hosted profile must use gateway or mcp")


def serve(root, host, port):
    settings.private(root, create=True)
    config = settings.load(root)
    if config.get("reader") == "gateway":
        local_brain.require_store(root)
    worker = Worker(root, config)
    with server(host, port, worker) as http:
        worker.initialize()
        thread = threading.Thread(target=worker.loop, name="dispatcher")
        signal.signal(signal.SIGTERM, lambda *_: worker.stop())
        signal.signal(signal.SIGINT, lambda *_: worker.stop())
        thread.start()
        print(f"Dispatcher listening on {host}:{http.server_port}", flush=True)
        try:
            http.timeout = 0.5
            while not worker.stopping.is_set() and thread.is_alive():
                http.handle_request()
        finally:
            worker.stop()
            thread.join()
