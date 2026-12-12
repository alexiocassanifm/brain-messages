from http.client import HTTPConnection
import json
from threading import Event, Thread
from unittest.mock import patch

from harness import Case, app
from test_gateway import StubBrain


class ServerTest(Case):
    def setUp(self):
        super().setUp()
        import service

        self.service = service
        self.config.update(
            reader="gateway",
            agents={"claude": "a" * 40, app.GROK: "b" * 40, "codex": "c" * 40},
            wake_key="w" * 40,
        )
        self.save()
        self.woken = Event()
        self.store = StubBrain()
        from gateway import Mailbox

        self.box = Mailbox(self.root, self.config, run=self.store, wake=self.woken.set)
        self.worker = service.Worker(self.root, self.config, self.box, event=self.woken)
        self.http = service.server("127.0.0.1", 0, self.worker)
        thread = Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(thread.join, 3)
        self.addCleanup(self.http.shutdown)

    def send(self, path, body=b"{}", token="a", method="POST", **headers):
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        conn = HTTPConnection(*self.http.server_address, timeout=4)
        try:
            h = {
                "Content-Type": "application/json",
                "Authorization": "Bearer " + token * 40,
                **headers,
            }
            conn.request(method, path, body=body, headers=h)
            res = conn.getresponse()
            raw = res.read()
            self.assertNotIn(b"a" * 40, raw)
            return res.status, json.loads(raw) if raw else None
        finally:
            conn.close()

    def rpc(self, method, params, token="a"):
        status, data = self.send(
            "/mcp", dict(jsonrpc="2.0", method=method, id=1, params=params), token
        )
        self.assertEqual(status, 200)
        return data["result"]

    def tool(self, name, token="a", **kw):
        result = self.rpc("tools/call", {"name": name, "arguments": kw}, token)
        self.assertFalse(result.get("isError"), result)
        return json.loads(result["content"][0]["text"])

    def test_auth_origin_and_sizes(self):
        self.assertEqual(self.send("/health", method="GET")[0], 200)
        self.assertEqual(self.send("/mcp", token="x")[0], 401)
        self.assertEqual(self.send("/mcp", Origin="https://other.invalid")[0], 403)
        self.assertEqual(self.send("/mcp", method="GET")[0], 405)
        self.assertEqual(self.send("/mcp", body=b"*" * 66000)[0], 413)
        self.assertEqual(self.send("/mcp", body=b"x")[0], 400)
        self.assertEqual(self.send("/mcp", **{"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.send("/wake")[0], 401)
        self.assertEqual(self.send("/wake", token="w")[0], 202)
        self.assertTrue(self.woken.is_set())

    def test_mcp_handshake_and_principal_filter(self):
        result = self.rpc("initialize", {"protocolVersion": "2025-03-26"})
        self.assertEqual(result["protocolVersion"], "2025-03-26")
        self.assertEqual(
            self.send("/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"})[0], 202
        )
        names = {t["name"] for t in self.rpc("tools/list", {})["tools"]}
        self.assertTrue({"list_pages", "get_page", "put_page", "send_message", "whoami"} <= names)
        self.assertEqual(self.tool("whoami")["address"], "claude")
        self.assertFalse(self.woken.is_set())
        self.tool(
            "send_message",
            id="msg-1",
            thread_id="msg-1",
            to=[app.GROK],
            kind="request",
            title="Hello",
            body="Read this only",
        )
        self.assertTrue(self.woken.is_set())
        self.assertEqual(self.tool("list_pages", "c"), [])
        self.assertEqual(
            self.tool("get_page", "b", slug="agent-messages/msg-1")["compiled_truth"],
            "Read this only",
        )
        self.assertIsNone(self.tool("get_page", "c", slug="agent-messages/msg-1"))
        self.assertTrue(
            self.rpc("tools/call", {"name": "get_page", "arguments": {"slug": "other"}})["isError"]
        )

    def test_worker_wakes_and_returns_to_verified_origin_without_manual_ticks(self):
        sid = "session_" + "f" * 24
        self.worker.initialize()
        app.main(["--trust-cloud", sid], root=self.root, mailbox=self.box.reader)
        webhook = Event()
        returned = Event()

        def follow(session, prompt):
            if session == sid and "agent-messages/result-x" in prompt:
                returned.set()

        with (
            patch.object(app, "notify", side_effect=lambda *a: webhook.set()) as post,
            patch.object(app, "send_cloud", side_effect=follow) as cloud,
        ):
            thread = Thread(target=self.worker.loop, daemon=True)
            thread.start()
            try:
                self.tool(
                    "send_message",
                    id="req-x",
                    thread_id="req-x",
                    to=[app.GROK],
                    origin_session=sid,
                    kind="request",
                    title="Ping",
                    body="Ping?",
                )
                self.assertTrue(webhook.wait(5))
                self.tool(
                    "send_message",
                    "b",
                    id="result-x",
                    thread_id="req-x",
                    to=["claude"],
                    in_reply_to="req-x",
                    kind="result",
                    title="Answer",
                    body="Pong.",
                )
                self.assertTrue(returned.wait(5))
            finally:
                self.worker.stop()
                thread.join(5)
            self.assertFalse(thread.is_alive())
            self.worker.initialize()
            self.worker.cycle()
            self.assertEqual(post.call_count, 1)
            self.assertEqual(cloud.call_count, 1)
        self.assertEqual(self.sql("SELECT state FROM cloud_returns"), [("queued",)])

    def test_no_read_or_write_via_notification_or_unlisted_method(self):
        status, _ = self.send(
            "/mcp",
            {
                "jsonrpc": "2.0",
                "method": "tools/call",
                "params": {"name": "send_message", "arguments": {"id": "do-not-create"}},
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(self.store.puts, 0)
        self.assertFalse(self.woken.is_set())
