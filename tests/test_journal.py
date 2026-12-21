from harness import Case, app


class JournalTest(Case):
    def test_idle_10k_then_insert_and_tied_timestamp(self):
        for i in range(10000):
            self.mail.add(f"old-{i}", "codex", "all", "info")
        self.initialize()
        self.mail.list_calls = 0
        self.tick()
        self.assertLessEqual(self.mail.list_calls, 2)
        self.assertEqual(self.mail.get_calls, 0)
        self.ask()
        self.tick()
        self.ask("tied")
        self.mail.pages["agent-messages/tied"]["updated_at"] = self.mail.pages[
            "agent-messages/req"
        ]["updated_at"]
        self.tick()
        self.assertEqual(self.hooks, [(app.GROK, "req"), (app.GROK, "tied")])
        self.assertEqual(self.mail.get_calls, 2)

    def test_tied_timestamp_across_pages_and_later_arrivals(self):
        self.config.update(batch_size=60, hourly_limit=100)
        self.save()
        self.initialize()
        stamp = "2026-01-02T12:00:00+00:00"
        expected = []

        def add_batch(size):
            for _ in range(size):
                mid = f"same-time-{len(expected)}"
                self.ask(mid)
                self.mail.pages[f"agent-messages/{mid}"]["updated_at"] = stamp
                expected.append(mid)

        def check_index_and_deliveries():
            rows = self.sql("SELECT id FROM mail")
            self.assertCountEqual([mid for (mid,) in rows], expected)
            self.assertCountEqual(self.hooks, [(app.GROK, mid) for mid in expected])

        add_batch(51)  # The first page holds 50 messages.
        self.tick()
        check_index_and_deliveries()
        add_batch(3)  # Same server timestamp as the previous cursor.
        self.tick()
        check_index_and_deliveries()
        self.tick()
        check_index_and_deliveries()
        self.tick("--reconcile")
        check_index_and_deliveries()

    def test_backdated_page_reconciled_without_replaying_history(self):
        self.ask("old")
        self.initialize()
        self.ask()
        self.mail.pages["agent-messages/req"]["updated_at"] = "2024-01-01T00:00:00Z"
        self.tick()
        self.assertFalse(self.hooks)
        self.tick("--reconcile")
        self.tick("--reconcile")
        self.assertEqual(self.hooks, [(app.GROK, "req")])

    def test_transient_read_failure_rolls_back_page_and_cursor(self):
        self.initialize()
        self.ask("one")
        self.ask("two")

        def broken(tool, **kw):
            if kw.get("slug") == "agent-messages/two":
                raise RuntimeError("offline")
            return self.mail(tool, **kw)

        with self.assertRaises(RuntimeError):
            self.tick(mailbox=broken)
        self.assertEqual(self.sql("SELECT count(*) FROM mail"), [(0,)])
        self.tick()
        self.tick()
        self.assertEqual(self.hooks, [(app.GROK, "one"), (app.GROK, "two")])

    def test_ack_and_receipt_do_not_wake_agents(self):
        self.initialize()
        self.ask()
        self.tick()
        self.mail.add("ack", app.GROK, "codex", "ack", thread_id="req", in_reply_to="req")
        self.tick()
        self.assertEqual(self.sql("SELECT state FROM mail WHERE id='req'"), [("accepted",)])
        self.reply()
        self.tick()
        self.mail.add("bad", "chatgpt", app.GROK, "receipt", thread_id="req", in_reply_to="reply")
        self.tick()
        self.assertEqual(self.sql("SELECT message_id,receipt FROM replies"), [("reply", None)])
        self.mail.add("got-it", "codex", app.GROK, "receipt", thread_id="req", in_reply_to="reply")
        self.tick()
        self.assertEqual(self.sql("SELECT message_id,receipt FROM replies"), [("reply", "got-it")])
        self.assertEqual(len(self.hooks), 1)

    def test_limit_and_batch(self):
        self.config.update(hourly_limit=3, batch_size=2)
        self.save()
        self.initialize()
        for i in range(5):
            self.ask(f"ask-{i}")
        self.tick()
        self.assertEqual(len(self.hooks), 2)
        self.tick()
        self.tick()
        self.assertEqual(len(self.hooks), 3)
        self.assertEqual(self.sql("SELECT count(*) FROM mail WHERE state='pending'"), [(2,)])

    def test_answer_before_origin_verification_cached(self):
        import hashlib

        sid = "session_" + "a" * 24
        self.initialize()
        self.ask(sender=app.CLAUDE, origin_session=sid)
        self.tick()
        self.reply(target=app.CLAUDE)
        self.tick()
        (challenge,) = self.sql("SELECT challenge FROM enrollments")[0]
        self.mail.add(
            "verify",
            app.CLAUDE,
            "hermes",
            "info",
            registration_for="req",
            in_reply_to="req",
            thread_id="req",
            origin_session=sid,
            registration_proof=hashlib.sha256(f"{challenge}:{sid}".encode()).hexdigest(),
        )
        self.mail.get_calls = 0
        self.tick()
        self.assertEqual(self.mail.get_calls, 1)
        self.assertEqual(self.chats[-1][0], sid)
        self.assertIn("agent-messages/reply", self.chats[-1][1])
        self.reply("late", target=app.CLAUDE)
        self.tick()
        self.assertEqual(len(self.chats), 2)

    def test_failed_or_wrongly_addressed_reply_cannot_reopen_work(self):
        self.initialize()
        self.ask()
        self.tick()
        self.reply("wrong", sender="chatgpt")
        self.reply("wrong-dest", target=app.CLAUDE)
        self.tick()
        self.assertEqual(self.sql("SELECT state FROM mail WHERE id='req'"), [("accepted",)])
        self.reply()
        self.tick()
        self.assertEqual(self.sql("SELECT message_id FROM replies"), [("reply",)])
        self.assertEqual(len(self.hooks), 1)

    def test_upgrade_v1_preserves_evidence(self):
        self.sql(
            "CREATE TABLE mail(id TEXT PRIMARY KEY, sender TEXT,target TEXT,state TEXT,"
            "sent INTEGER, attempts INTEGER DEFAULT 0,due INTEGER DEFAULT 0)"
        )
        self.sql(
            "CREATE TABLE replies(parent TEXT,sender TEXT,recipient TEXT,PRIMARY KEY(parent,sender,recipient))"
        )
        self.sql("INSERT INTO mail(id,state) VALUES ('old','history')")
        self.sql("PRAGMA user_version=1")
        self.ask("old")
        self.tick()
        self.assertEqual(self.sql("SELECT state FROM mail WHERE id='old'"), [("history",)])
        self.assertEqual(self.sql("PRAGMA user_version"), [(2,)])
        self.assertFalse(self.hooks)

    def test_unproven_project_answer_indexed_before_request_does_not_consume_it(self):
        self.initialize()
        self.sql("INSERT INTO project_routes VALUES (?,?)", "demo", "session_" + "p" * 24)
        self.reply("early", "req", app.CLAUDE, app.GROK)
        self.ask("req", app.GROK, app.CLAUDE, mode="new", project="demo")
        self.tick()
        self.assertEqual(len(self.chats), 1)
        self.assertEqual(self.sql("SELECT state FROM mail WHERE id='req'"), [("accepted",)])
        self.assertEqual(self.sql("SELECT * FROM replies"), [])
