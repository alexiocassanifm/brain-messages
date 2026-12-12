from pathlib import Path
import json
import subprocess
import unittest

BASE = Path(__file__).resolve().parents[1]


class DeployTest(unittest.TestCase):
    def test_build_context_is_an_allow_list(self):
        ignore = (BASE / ".dockerignore").read_text().splitlines()
        self.assertEqual(ignore[0], "**")
        self.assertNotIn("!**", ignore)
        docker = (BASE / "Dockerfile").read_text()
        self.assertNotIn("COPY . ", docker)
        self.assertIn("USER 10002:10002", docker)
        self.assertIn("HEALTHCHECK", docker)
        self.assertNotIn("BRAIN_CONFIG_JSON", docker)

    def test_private_defaults_and_persistence(self):
        compose = (BASE / "compose.yaml").read_text()
        self.assertIn("127.0.0.1:", compose)
        self.assertIn(":/data", compose)
        config = json.loads((BASE / "railway.json").read_text())
        self.assertEqual(config["deploy"]["healthcheckPath"], "/health")
        self.assertEqual(config["deploy"]["restartPolicyType"], "ALWAYS")
        self.assertFalse(config["deploy"]["sleepApplication"])
        self.assertEqual(config["deploy"]["numReplicas"], 1)
        for script in ("entrypoint.sh","smoke.sh"):
            subprocess.run(["sh", "-n", str(BASE / "deploy" / script)], check=True)
