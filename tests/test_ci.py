"""Public contribution checks must work on untrusted forks without credentials."""

from pathlib import Path
import unittest


class WorkflowTest(unittest.TestCase):
    def test_isolated_privacy_and_style_checks(self):
        base = Path(__file__).resolve().parents[1]
        workflow = (base / ".github/workflows/ci.yml").read_text()
        self.assertIn("fetch-depth: 0", workflow)
        self.assertRegex(workflow, r"ghcr.io/gitleaks/gitleaks@sha256:[0-9a-f]{64}")
        self.assertIn("--redact=100", workflow)
        self.assertIn("--network none", workflow)
        self.assertIn("ruff format --check", workflow)
