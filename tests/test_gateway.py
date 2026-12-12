from copy import deepcopy
import json
from unittest.mock import patch

from harness import Case, app
import settings


class StubBrain:
    """Apply GBrain's storage shape, with the envelope separated from the body."""

    def __init__(self):
        self.pages = {}
        self.puts = 0

    def __call__(self, action, slug, *args, content=None, **kw):
        if action == "get":
            return deepcopy(self.pages.get(slug))
        if action != "put":
            raise ValueError(action)
        assert slug not in self.pages
        self.puts += 1
        _, header, body = content.split("---\n", 2)
        meta = {
            k: json.loads(v.strip())
            for k, v in (line.split(":", 1) for line in header.splitlines())
        }
        self.pages[slug] = dict(
            slug=slug,
            source_id="default",
            title=meta.pop("title"),
            tags=meta.pop("tags"),
            type=meta.pop("type"),
            compiled_truth=body.strip(),
            created_at="2026-01-01T10:00:00Z",
            frontmatter=meta | {"trust_tier": "agent_written"},
            timeline="never-return",
            owner="never-return",
        )


class GatewayTest(Case):
    def setUp(self):
        super().setUp()
        from gateway import Mailbox

        self.config.update(
            reader="gateway",
            agents={"claude": "a" * 40, app.GROK: "b" * 40, "codex": "c" * 40},
            cloud=True,
        )
        self.save()
        self.store = StubBrain()
        self.box = Mailbox(self.root, self.config, run=self.store)
        self.req = {
            "id": "ask-a",
            "to": [app.GROK],
            "kind": "request",
            "thread_id": "ask-a",
            "title": "Synthetic request",
            "body": "Hello.",
        }
        self.answer = {
            "id": "result-a",
            "to": [app.CLAUDE],
            "kind": "result",
            "thread_id": "ask-a",
            "in_reply_to": "ask-a",
            "title": "Answer",
            "body": "World.",
        }

    def send(self, role, data):
        return self.box.call(role, "send_message", **data)

    def test_identity_is_credential_bound(self):
        self.assertEqual(self.box.authenticate("Bearer " + "b" * 40), app.GROK)
        for header in [None, "Bearer ", "b" * 40, "Bearer " + "z" * 40, "Bearer À"]:
            self.assertIsNone(self.box.authenticate(header))
        for keys in [{"bad user": "x" * 40}, {"a": "x"}, {"a": "a" * 40, "b": "a" * 40}, {}]:
            with self.assertRaises(ValueError):
                settings.validate(self.config | {"agents": keys})
        with self.assertRaises(ValueError):
            self.send(app.CLAUDE, self.req | {"from": "codex"})
        with self.assertRaises(ValueError):
            self.send("codex", self.req | {"to": ["stranger"]})
        self.assertEqual(self.store.puts, 0)

    def test_idempotent_storage_and_private_visibility(self):
        self.send(app.CLAUDE, self.req)
        self.send(app.CLAUDE, self.req)
        self.assertEqual(self.store.puts, 1)
        for actor, msg in [(app.CLAUDE, self.req | {"body": "Changed."}), ("codex", self.req)]:
            with self.assertRaises(ValueError):
                self.send(actor, msg)
        for actor in (app.CLAUDE, app.GROK):
            page = self.box.call(actor, "get_page", slug="agent-messages/ask-a")
            self.assertEqual(page["frontmatter"]["from"], app.CLAUDE)
            self.assertNotIn("never-return", json.dumps(page))
            self.assertEqual(len(self.box.call(actor, "list_pages")), 1)
        self.assertEqual(self.box.call("codex", "list_pages"), [])
        self.assertIsNone(self.box.call("codex", "get_page", slug="agent-messages/ask-a"))
        for args in [
            dict(slug="projects/private"),
            dict(slug="agent-messages/ask-a", source_id="workspace"),
        ]:
            with self.assertRaises(ValueError):
                self.box.call(app.CLAUDE, "get_page", **args)

    def test_only_a_recipient_can_reply_once(self):
        self.send(app.CLAUDE, self.req)
        for actor, msg in [
            ("codex", self.answer),
            (app.GROK, self.answer | {"to": ["codex"]}),
            (app.GROK, self.answer | {"thread_id": "other"}),
            (app.GROK, self.answer | {"in_reply_to": "missing"}),
        ]:
            with self.assertRaises(ValueError):
                self.send(actor, msg)
        self.send(app.GROK, self.answer)
        self.send(app.GROK, self.answer)
        with self.assertRaises(ValueError):
            self.send(app.GROK, self.answer | {"id": "extra"})
        self.send(
            app.CLAUDE, self.req | {"id": "seen", "kind": "receipt", "in_reply_to": "result-a"}
        )
        self.assertEqual(self.store.puts, 3)

        with self.assertRaises(ValueError):
            self.send(
                app.CLAUDE,
                self.req | {"id": "seen-again", "kind": "receipt", "in_reply_to": "result-a"},
            )

    def test_cloud_opt_in_receipt_returns_to_original_responder_only(self):
        sid = "session_" + "g" * 24
        self.config["read_receipts"] = True
        self.save()
        self.initialize()
        self.tick("--trust-cloud", sid)
        self.send(app.CLAUDE, self.req | {"origin_session": sid})
        self.tick(mailbox=self.box.reader)
        self.send(app.GROK, self.answer)
        self.tick(mailbox=self.box.reader)
        self.assertIn("kind receipt", self.chats[-1][1])
        self.assertIn("in_reply_to result-a", self.chats[-1][1])
        self.assertIn(app.GROK, self.chats[-1][1])
        with self.assertRaises(ValueError):
            self.send(
                app.CLAUDE,
                self.req
                | {"id": "seen", "to": ["hermes"], "kind": "info", "in_reply_to": "result-a"},
            )
        self.send(
            app.CLAUDE, self.req | {"id": "seen", "kind": "receipt", "in_reply_to": "result-a"}
        )
        self.tick(mailbox=self.box.reader)
        self.assertEqual(self.sql("SELECT state FROM cloud_returns"), [("received",)])
        self.assertEqual(len(self.hooks), 1)
        self.assertEqual(len(self.chats), 1)

    def test_receipt_instruction_is_off_by_default(self):
        prompts = []
        app.send_followup(
            "ask-a", "session_" + "f" * 24, "result-a", cloud=lambda _, p: prompts.append(p)
        )
        self.assertNotIn("kind receipt", prompts[0])
        with self.assertRaises(ValueError):
            settings.validate(self.config | {"read_receipts": "false"})

    def test_gateway_only_dispatches_authenticated_writes(self):
        self.initialize()
        self.send(app.CLAUDE, self.req)
        self.tick(mailbox=self.box.reader)
        self.assertEqual(self.hooks, [(app.GROK, "ask-a")])
        self.store.pages["agent-messages/ask-a"]["compiled_truth"] = (
            "Out-of-band edits are untrusted."
        )
        with self.assertRaises((ValueError, RuntimeError)):
            self.box.call(app.GROK, "get_page", slug="agent-messages/ask-a")
        self.assertIsNone(self.box.call("codex", "get_page", slug="agent-messages/missing"))

    def test_write_lost_after_commit_reconciles_exact_payload(self):
        real = self.box.run

        def fail(action, *args, **kw):
            result = real(action, *args, **kw)
            if action == "put":
                raise TimeoutError
            return result

        with patch.object(self.box, "run", fail), self.assertRaises(TimeoutError):
            self.send(app.CLAUDE, self.req)
        self.assertEqual(self.box.call(app.GROK, "list_pages"), [])
        self.send(app.CLAUDE, self.req)
        self.assertEqual(self.store.puts, 1)
        self.assertEqual(len(self.box.call(app.GROK, "list_pages")), 1)

    def test_raw_page_cannot_be_adopted(self):
        self.store.pages["agent-messages/ask-a"] = {"slug": "agent-messages/ask-a"}
        with self.assertRaises(ValueError):
            self.send(app.CLAUDE, self.req)
        self.assertEqual(self.box.call(app.GROK, "list_pages"), [])

    def test_markdown_and_strict_validation(self):
        slug = "agent-messages/ask-a"
        md = """---
title: A real request
type: note
tags: [agent-message]
id: ask-a
thread_id: ask-a
from: claude
to: [grok.chief-of-staff]
kind: request
---
Safe body
"""
        for invalid in [
            md.replace("from: claude", "from: codex"),
            md.replace("to:", "to: [codex]\nto:"),
            md.replace("id: ask-a", "id: another"),
            md.replace("kind:", "owner: admin\nkind:"),
            md.replace("agent-message", "other"),
            md.replace("to: [grok.chief-of-staff]", "to: [all]"),
        ]:
            with self.assertRaises(ValueError):
                self.box.call("claude", "put_page", slug=slug, content=invalid)
        self.box.call("claude", "put_page", slug=slug, content=md)
        self.assertEqual(
            self.box.call(app.GROK, "get_page", slug=slug)["compiled_truth"], "Safe body"
        )

    def test_bad_project_proof_does_not_consume_the_terminal_slot(self):
        import hashlib

        self.initialize()
        self.sql("INSERT INTO project_routes VALUES (?,?)", "demo", "session_" + "p" * 24)
        self.send(app.GROK, self.req | {"to": [app.CLAUDE], "mode": "new", "project": "demo"})
        invalid = self.answer | {"to": [app.GROK]}
        with self.assertRaises(ValueError):
            self.send(app.CLAUDE, invalid)
        self.tick(mailbox=self.box.reader)
        challenge = self.sql("SELECT challenge FROM enrollments")[0][0]
        child = "session_" + "r" * 24
        signed = invalid | {
            "origin_session": child,
            "registration_for": "ask-a",
            "registration_proof": hashlib.sha256(f"{challenge}:{child}".encode()).hexdigest(),
        }
        with self.assertRaises(ValueError):
            self.send(app.CLAUDE, signed | {"project": "wrong"})
        self.send(app.CLAUDE, signed)
        self.tick(mailbox=self.box.reader)
        self.send(app.CLAUDE, signed)
        self.tick(mailbox=self.box.reader)
        self.assertEqual(self.hooks, [(app.GROK, "result-a")])
        self.assertEqual(self.store.puts, 2)
