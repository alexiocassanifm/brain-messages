"""Provider-independent delivery and wire contracts with synthetic keys."""

import hashlib
import hmac
import json
import os
import subprocess
from unittest.mock import patch
from urllib.error import HTTPError

from harness import Case, app


def hook(adapter="webhook"):
    return {
        "adapter": adapter,
        "key": "fixture-only",
        "host": "bot.example.org",
        "url": "https://bot.example.org/incoming",
    }


class AdapterTest(Case):
    def test_generic_round_trip_with_dedup(self):
        self.config["hooks"] = {"review-bot": hook() | {"returns": True}, "writer": hook()}
        self.save()
        self.initialize()
        self.ask(sender="review-bot", target="writer")
        self.tick()
        self.reply(sender="writer", target="review-bot")
        self.tick()
        self.reply("extra", sender="writer", target="review-bot")
        self.tick()
        self.assertEqual(self.hooks, [("writer", "req"), ("review-bot", "reply")])

    def test_hook_destination_is_private_and_fixed(self):
        from adapters import validate_hook

        for changes in (
            {"url": "http://bot.example.org/test"},
            {"host": "other.example.org"},
            {"url": "https://auth@bot.example.org/h"},
            {"url": "https://bot.example.org/x#f"},
            {"key": "a\nb"},
            {"adapter": "run-command"},
            {"url": "https://bot.example.org/"},
            {"adapter": "claude"},
            {"host": "bot.example.org:443"},
            {"returns": "yes"},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    validate_hook("reviewer", hook() | changes)
        with self.assertRaises(ValueError):
            validate_hook("claude", hook())
        with self.assertRaises(ValueError):
            validate_hook(app.GROK, {"url": "https://wrong.example.org/trigger", "key": "demo"})

    def test_webhook_formats(self):
        from adapters import make_request

        self.config["hooks"] = {name: hook(name) for name in ("hermes", "openclaw", "webhook")}
        for name in ("claude", app.GROK, "hermes", "openclaw", "webhook"):
            with self.subTest(target=name):
                req = make_request(name, "msg-a", self.config, now=1234)
                data = json.loads(req.data)
                h = {k.lower(): v for k, v in req.header_items()}
                self.assertEqual(h["idempotency-key"], "msg-a")
                if name == "hermes":
                    self.assertNotIn("authorization", h)
                    signature = hmac.new(
                        b"fixture-only", b"1234." + req.data, hashlib.sha256
                    ).hexdigest()
                    self.assertEqual(h["x-webhook-signature-v2"], signature)
                    self.assertEqual(h["x-webhook-timestamp"], "1234")
                else:
                    self.assertTrue(h["authorization"].startswith("Bearer "))
                if name == "openclaw":
                    self.assertIn("msg-a", data["message"])
                    self.assertFalse(data["deliver"])
                    self.assertNotIn("sessionKey", data)
                elif name == "claude":
                    self.assertEqual(data, {"text": "msg-a"})
                else:
                    self.assertEqual(data, {"message_id": "msg-a"})
        with self.assertRaises(ValueError):
            make_request("webhook", "not a message id", self.config)

    def test_codex_local_uuid_only_no_parent_secrets(self):
        from adapters import notify, validate_hook

        ident = "1234abcd-1234-4567-88ab-1234567890ab"
        cfg = {
            "adapter": "codex",
            "session": ident,
            "workspace": str(self.root),
            "home": str(self.root),
            "executable": "/usr/local/bin/codex",
        }
        for change in ({"session": "--last"}, {"workspace": "."}, {"executable": "bash -c"}):
            with self.assertRaises(ValueError):
                validate_hook("codex", cfg | change)
        output = (
            json.dumps({"type": "thread.started", "thread_id": ident})
            + '\n{"type":"turn.completed"}'
        )
        with patch.dict(os.environ, BRAIN_READ_TOKEN="hidden"), patch("subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, stdout=output, stderr="")
            notify("codex", "ask-test", {"hooks": {"codex": cfg}})
            args = run.call_args.args[0]
            self.assertIn("read-only", args)
            self.assertIn(ident, args)
            self.assertIn("ask-test", args[-1])
            self.assertNotIn("hidden", str(run.call_args))
            self.assertNotIn("--last", args)
            run.return_value = subprocess.CompletedProcess([], 0, stdout="{}", stderr="")
            with self.assertRaises(RuntimeError):
                notify("codex", "ask-test", {"hooks": {"codex": cfg}})

    def test_codex_return_route_requires_matching_operator_uuid(self):
        ident = "1234abcd-1234-4567-88ab-1234567890ab"
        self.config["hooks"] = {
            "codex": {
                "adapter": "codex",
                "returns": True,
                "session": ident,
                "workspace": str(self.root),
                "home": str(self.root),
                "executable": "/usr/local/bin/codex",
            }
        }
        self.save()
        self.initialize()
        for i, orig in enumerate((ident, "other", None)):
            self.ask(f"ask-{i}", origin_session=orig)
            self.tick()
            self.reply(f"res-{i}", f"ask-{i}")
            self.tick()
        self.assertEqual([mid for target, mid in self.hooks if target == "codex"], ["res-0"])

    def test_server_error_is_not_blindly_retried(self):
        self.initialize()
        self.ask()

        def bad(*args):
            raise HTTPError("https://bot.example.org/", 503, "outage", {}, None)

        with self.assertRaises((SystemExit, RuntimeError)):
            self.tick(webhook=bad)
        self.assertEqual(self.sql("SELECT state FROM mail WHERE id='req'"), [("uncertain",)])

    def test_untrusted_fields_never_create_routes(self):
        self.initialize()
        self.ask(target="unknown", url="https://untrusted.invalid/post")
        self.ask("other", sender="nobody", target=app.GROK)
        self.tick()
        self.assertEqual(self.hooks, [])
