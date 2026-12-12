from harness import Case, app
from test_operator import OperatorTest as _OperatorTest
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
import settings


class SetupTest(Case):
    command = _OperatorTest.command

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
                self.assertEqual(app.reader({"reader":"mcp", "mcp_url":"https://lab.example.org/mcp",
                                             "read_token":"private"}),
                                 ("Bearer private", "https://lab.example.org/mcp"))

    def test_gateway_refuses_foreign_credentials_and_ambient_brain(self):
        cfg = {"reader":"gateway", "agents":{"claude":"a"*40}}
        with self.assertRaises(ValueError):
            settings.validate(cfg | {"mcp_url":"https://brain.example.org/mcp"})
        import local_brain
        with patch.dict(os.environ, {"GBRAIN_DATABASE_URL": "postgres://unused", "BRAIN_CONFIG_JSON": "hidden"}):
            opts = local_brain.isolated_environment(self.root)
        self.assertNotIn("GBRAIN_DATABASE_URL", opts)
        self.assertNotIn("BRAIN_CONFIG_JSON", opts)
        self.assertTrue(Path(opts["GBRAIN_HOME"]).is_relative_to(self.root))

    def test_serve_and_onboarding_public_entrypoints(self):
        self.assertIn("--bootstrap", self.command("serve", "--help"))
        self.assertIn("--port", self.command("serve", "--help"))
        self.assertIn("--gateway", self.command("setup", "--help"))
        self.assertIn("--only", self.command("configure", "--help"))


del _OperatorTest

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
        self.config = {"reader":"mcp", "read_token":"private", "mcp_url":"https://lab.invalid/mcp"}
        self.save()
        with patch("local_brain.initialize") as init:
            service.bootstrap(self.root)
        init.assert_not_called()
