from harness import Case, app
import json


class OperatorTest(Case):
    def test_operator_reads_without_waking_or_contacting_providers(self):
        self.initialize()
        self.ask()
        self.mail.add("notice", "chatgpt", "all", "info")
        self.tick()
        status = json.loads(self.command("status", "--json"))
        self.assertEqual(status["requests"], {"accepted": 1})
        self.assertIn("accepted", self.command("trace", "req"))
        listing = json.loads(self.command("inbox", "--for", app.GROK, "--json"))
        self.assertEqual({m["id"] for m in listing}, {"req", "notice"})
        self.assertIn("grok.chief-of-staff", self.command("agents"))
        self.assertNotIn("incoming", self.command("agents"))
        self.assertEqual(len(self.hooks), 1)
        self.reply()
        self.tick()
        receipt = json.loads(self.command("trace", "reply", "--json"))
        self.assertEqual(receipt["id"], "req")
        self.assertEqual(receipt["reply"], "reply")
        self.assertEqual(receipt["answer"], "result")
        self.assertIsNone(receipt["receipt"])
        self.assertIn("Unknown", self.command("trace", "missing", ok=False))

    def test_uncertain_needs_reconciliation_and_queues_only(self):
        self.initialize()
        self.ask()

        def lost(*args):
            raise TimeoutError

        with self.assertRaises(RuntimeError):
            self.tick(webhook=lost)
        self.assertIn("uncertain", self.command("status"))
        self.assertIn("confirm-not-delivered", self.command("retry", "req", ok=False))
        self.command("retry", "req", "--confirm-not-delivered")
        self.assertEqual(
            self.sql("SELECT state,attempts FROM mail WHERE id='req'"), [("pending", 1)]
        )
        self.tick()
        self.assertEqual(len(self.hooks), 1)
        self.command("retry", "req", "--confirm-not-delivered", ok=False)
        self.reply()
        self.tick()
        self.command("retry", "req", "--confirm-not-delivered", ok=False)
        self.assertIn("operator-requeued", self.command("trace", "req"))

    def test_retry_ambiguous_return_only_by_reply_id(self):
        self.initialize()
        self.ask(sender=app.GROK, target=app.CLAUDE)
        self.tick()
        self.reply(sender=app.CLAUDE, target=app.GROK)

        def lost(*args):
            raise TimeoutError

        with self.assertRaises(RuntimeError):
            self.tick(webhook=lost)
        self.command("retry", "req", "--confirm-not-delivered", ok=False)
        self.command("retry", "reply", "--confirm-not-delivered")
        self.tick()
        self.assertEqual(self.hooks, [(app.CLAUDE, "req"), (app.GROK, "reply")])
        self.assertIn("queued", self.command("trace", "req"))
        self.command("retry", "reply", "--confirm-not-delivered", ok=False)

    def test_private_settings_required_by_tick_before_network(self):
        self.initialize()
        (self.root / "credentials.json").chmod(0o644)
        with self.assertRaisesRegex((RuntimeError, ValueError), "0600"):
            self.tick()
        self.assertIn("0600", self.command("agents", ok=False))

    def test_bad_limit_fails_before_init(self):
        self.config["hourly_limit"] = -1
        self.save()
        with self.assertRaisesRegex(ValueError, "hourly_limit"):
            self.initialize()
        self.assertFalse((self.root / "mail.sqlite").exists())

    def test_readonly_status_never_initializes(self):
        self.assertIn("init", self.command("status", ok=False))
        self.assertFalse((self.root / "mail.sqlite").exists())

    def test_live_inbox_requires_no_journal_and_never_renders_content(self):
        import operations

        self.ask("req", app.GROK, app.CLAUDE)
        self.reply("answer", "req", app.CLAUDE, app.GROK)
        self.mail.add("notice", "chatgpt", "all", "info")
        self.mail.pages["agent-messages/req"].update(title="private", compiled_truth="secret")
        data = operations.live_inbox(self.mail, app.CLAUDE, 2)
        self.assertEqual([x["id"] for x in data], ["notice", "req"])
        self.assertNotIn("secret", json.dumps(data))
        self.assertNotIn("private", json.dumps(data))
        self.assertFalse((self.root / "mail.sqlite").exists())
        self.assertIn("--live", self.command("inbox", "--help"))

    def test_matching_receipt_resolves_uncertain_returns(self):
        self.initialize()
        self.ask(sender=app.GROK, target=app.CLAUDE)
        self.tick()
        self.reply(sender=app.CLAUDE, target=app.GROK)

        def lost(*args):
            raise TimeoutError

        with self.assertRaises(RuntimeError):
            self.tick(webhook=lost)
        self.mail.add(
            "received", app.GROK, app.CLAUDE, "receipt", thread_id="req", in_reply_to="reply"
        )
        self.tick()
        self.assertEqual(json.loads(self.command("status", "--json"))["attention"], [])
        self.assertEqual(
            json.loads(self.command("trace", "req", "--json"))["return_state"], "received"
        )
        self.command("retry", "reply", "--confirm-not-delivered", ok=False)
        self.assertEqual(self.hooks, [(app.CLAUDE, "req")])

    def test_ack_received_before_requeued_send_prevents_a_duplicate(self):
        self.initialize()
        self.ask()

        def lost(*args):
            raise TimeoutError

        with self.assertRaises(RuntimeError):
            self.tick(webhook=lost)
        self.command("retry", "req", "--confirm-not-delivered")
        self.mail.add("acked", app.GROK, "codex", "ack", thread_id="req", in_reply_to="req")
        self.tick()
        self.assertFalse(self.hooks)
        self.assertEqual(
            self.sql("SELECT state,ack FROM mail WHERE id='req'"), [("accepted", "acked")]
        )
