from pathlib import Path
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
        self.assertFalse((BASE / "railway.json").exists())
        spec = (BASE / ".railway/railway.ts").read_text()
        for value in (
            'export const partial = "brain-messages"',
            '"/data": data',
            'healthcheck: "/health"',
            'restartPolicyType: "ALWAYS"',
            "sleepApplication: false",
            "replicas: 1",
            'builder: "DOCKERFILE"',
        ):
            self.assertIn(value, spec)
        for forbidden in ("BRAIN_CONFIG_JSON", "secret", "publicDomain", "https://"):
            self.assertNotIn(forbidden, spec)
        for script in ("entrypoint.sh", "smoke.sh"):
            subprocess.run(["sh", "-n", str(BASE / "deploy" / script)], check=True)
