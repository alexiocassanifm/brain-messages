"""Exercise the same executable a new user sees, without a brain or credentials."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "brain-messages"


class DemoTest(unittest.TestCase):
    def invoke(self, *args, answers=""):
        with tempfile.TemporaryDirectory() as home:
            state = Path(home) / "real-state"
            state.mkdir()
            (state / "credentials.json").write_text("never-read-this")
            env = dict(
                PATH=os.environ["PATH"],
                HOME=home,
                BRAIN_STATE_DIR=str(state),
                BRAIN_MCP_URL="https://invalid.invalid/mcp",
                PYTHONDONTWRITEBYTECODE="1",
            )
            result = subprocess.run(
                [CLI, "demo", *args],
                input=answers,
                env=env,
                cwd=home,
                text=True,
                capture_output=True,
                timeout=15,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual([p.name for p in state.iterdir()], ["credentials.json"])
            self.assertEqual((state / "credentials.json").read_text(), "never-read-this")
            self.assertNotIn("session_", result.stdout)
            self.assertNotIn("never-read-this", result.stdout + result.stderr)
            return result.stdout

    def test_reverse_and_duplicate(self):
        data = json.loads(self.invoke("--json"))
        self.assertEqual(data["mode"], "simulation")
        self.assertEqual(data["notifications"], ["ask-a", "ask-b"])
        self.assertEqual(
            data["returns"],
            [
                {"chat": "B", "reply": "reply-b", "request": "ask-b"},
                {"chat": "A", "reply": "reply-a", "request": "ask-a"},
            ],
        )
        self.assertTrue(data["verified"])
        self.assertIn("duplicate", " ".join(data["steps"]).lower())

    def test_story_and_pause(self):
        output = self.invoke()
        self.assertIn("Claude A", output)
        self.assertIn("Claude B", output)
        self.assertIn("Grok", output)
        self.assertIn("Offline", output)
        self.assertIn("2/2", output)
        self.assertIn("Enter", self.invoke("--step", answers="\n" * 24))
