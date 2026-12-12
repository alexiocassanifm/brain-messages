from harness import Case, app
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
import settings


class SetupTest(Case):
    def test_setup_preview_and_agent_discovery_do_not_change_anything(self):
        with tempfile.TemporaryDirectory() as home:
            output = self.command("setup", "--dry-run", env={"BRAIN_STATE_DIR": home})
            self.assertIn("gbrain", output.lower())
            self.assertIn("claude", output.lower())
            self.assertIn("codex", output.lower())
            self.assertFalse(list(Path(home).iterdir()))

    def test_gateway_credentials_are_generated_once(self):
        with tempfile.TemporaryDirectory() as home:
            env = {"BRAIN_STATE_DIR": home}
            args = ["keys", "--agents", "claude,grok.chief-of-staff,codex"]
            output = self.command(*args, env=env)
            path = Path(home) / "credentials.json"
            cfg = json.loads(path.read_text())
            self.assertEqual(cfg["reader"], "gateway")
            self.assertFalse(cfg["cloud"])
            self.assertEqual(len(set(cfg["agents"].values())), 3)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(cfg["agents"]["codex"], output)
            self.command(*args, ok=False, env=env)
            self.assertEqual(json.loads(path.read_text()), cfg)

    def test_remote_bearer_uses_declared_endpoint_only(self):
        with patch.dict(os.environ, {"BRAIN_MCP_URL": "https://ignored.invalid/mcp"}):
            with patch.dict(app.brain, {"connect_mcp": lambda token, url: (token, url)}):
                self.assertEqual(
                    app.reader(
                        {
                            "reader": "mcp",
                            "mcp_url": "https://lab.example.org/mcp",
                            "read_token": "private",
                        }
                    ),
                    ("Bearer private", "https://lab.example.org/mcp"),
                )

    def test_gateway_refuses_foreign_credentials_and_ambient_brain(self):
        cfg = {"reader": "gateway", "agents": {"claude": "a" * 40}}
        with self.assertRaises(ValueError):
            settings.validate(cfg | {"mcp_url": "https://brain.example.org/mcp"})
        import local_brain

        with patch.dict(
            os.environ, {"GBRAIN_DATABASE_URL": "postgres://unused", "BRAIN_CONFIG_JSON": "hidden"}
        ):
            opts = local_brain.isolated_environment(self.root)
        self.assertNotIn("GBRAIN_DATABASE_URL", opts)
        self.assertNotIn("BRAIN_CONFIG_JSON", opts)
        self.assertTrue(Path(opts["GBRAIN_HOME"]).is_relative_to(self.root))

    def test_serve_and_onboarding_public_entrypoints(self):
        self.assertIn("--bootstrap", self.command("serve", "--help"))
        self.assertIn("--port", self.command("serve", "--help"))
        self.assertIn("--gateway", self.command("setup", "--help"))
        self.assertIn("--only", self.command("configure", "--help"))


class BootstrapTest(Case):
    def test_existing_journal_requires_previous_keys(self):
        import service

        self.initialize()
        with patch.object(settings, "configured", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "credentials"):
                service.bootstrap(self.root)

    def test_ambient_user_profile_not_allowed_in_container(self):
        import service

        with self.assertRaisesRegex(ValueError, "hosted"):
            service.bootstrap(self.root)

    def test_mcp_bootstrap_for_existing_remote_brain_is_read_only(self):
        import service

        self.config = {
            "reader": "mcp",
            "read_token": "private",
            "mcp_url": "https://lab.invalid/mcp",
        }
        self.save()
        with patch("local_brain.initialize") as init:
            service.bootstrap(self.root)
        init.assert_not_called()

    def test_keys_do_not_reassign_an_existing_mailbox(self):
        with tempfile.TemporaryDirectory() as home:
            (Path(home) / "gateway.sqlite").touch()
            output = self.command("keys", env={"BRAIN_STATE_DIR": home}, ok=False)
            self.assertIn("Restore", output)
            self.assertFalse((Path(home) / "credentials.json").exists())

    def test_missing_gateway_cannot_initialize_history(self):
        with tempfile.TemporaryDirectory() as home:
            env = {"BRAIN_STATE_DIR": home}
            self.command("keys", env=env)
            output = self.command("init", env=env, ok=False)
            self.assertIn("setup --gateway", output)
            self.assertFalse((Path(home) / "mail.sqlite").exists())

    def test_journal_rejects_different_source_but_keys_can_rotate(self):
        self.config = {
            "reader": "mcp",
            "mcp_url": "https://first.example.org/mcp",
            "read_token": "fixture",
        }
        self.save()
        self.initialize()
        self.config["read_token"] = "rotated"
        self.save()
        self.tick()
        self.config["mcp_url"] = "https://second.example.org/mcp"
        self.save()
        with self.assertRaisesRegex(RuntimeError, "different mailbox"):
            self.tick()
        self.config = {"reader": "cli"}
        self.save()
        with self.assertRaisesRegex(RuntimeError, "different mailbox"):
            self.tick()
        self.assertNotIn("fixture", repr(self.sql("SELECT * FROM checkpoint")))


class CloudAuthTest(Case):
    def test_wrong_owner_fails_before_invoking_cli(self):
        runtime = self.root / "claude-runtime"
        cfg = runtime / "config"
        cfg.mkdir(mode=0o700, parents=True)
        runtime.chmod(0o700)
        key = cfg / ".credentials.json"
        key.write_text("fixture")
        key.chmod(0o600)
        with (
            patch.object(app, "ROOT", self.root),
            patch("os.geteuid", return_value=os.geteuid() + 1),
            patch("subprocess.run") as run,
        ):
            with self.assertRaisesRegex(RuntimeError, "owner"):
                app.send_cloud("session_" + "f" * 24, "Synthetic")
            run.assert_not_called()

    def test_cloud_check_only_discloses_status_and_uses_dedicated_home(self):
        binary = self.root / "claude"
        binary.write_text("""#!/bin/sh
set -eu
test "$*" = "auth status --json"
test "$CLAUDE_CONFIG_DIR" = "$HOME/config"
test -z "${BRAIN_READ_TOKEN:-}"
printf '%s' '{"loggedIn":true,"email":"fixture"}'
""")
        binary.chmod(0o700)
        key = {"BRAIN_CLAUDE_BIN": str(binary), "BRAIN_READ_TOKEN": "fixture"}
        self.assertIn("authenticated", self.command("cloud-status", env=key))
        self.assertEqual((self.root / "claude-runtime/config").stat().st_mode & 0o777, 0o700)
        binary.write_text('#!/bin/sh\necho \'{"loggedIn":false,"email":"fixture"}\'\nexit 1\n')
        self.assertIn("cloud-login", self.command("cloud-status", env=key, ok=False))

    def test_non_interactive_login_never_prompts_or_logs(self):
        self.assertIn("interactive", self.command("cloud-login", ok=False))
