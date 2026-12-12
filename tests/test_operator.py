from harness import BASE, Case, app
import json
import os
import subprocess
from urllib.error import HTTPError


class OperatorTest(Case):
    def command(self, *args, ok=True, env=None):
        opts = dict(HOME=str(self.root), BRAIN_STATE_DIR=str(self.root), PATH=os.environ["PATH"],
                    PYTHONDONTWRITEBYTECODE="1")
        opts.update(env or {})
        res = subprocess.run([BASE / "brain-messages", *args], env=opts, cwd=self.root, text=True,
                             capture_output=True, timeout=15)
        self.assertNotIn("fixture", res.stdout + res.stderr)
        self.assertNotIn("session_", res.stdout + res.stderr)
        if ok:
            self.assertEqual(res.returncode, 0, res.stderr)
        else:
            self.assertNotEqual(res.returncode, 0)
        return res.stdout if ok else res.stderr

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
        self.assertEqual(self.sql("SELECT state,attempts FROM mail WHERE id='req'"), [("pending", 1)])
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
