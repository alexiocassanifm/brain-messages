from pathlib import Path
import re
import subprocess
import unittest

BASE = Path(__file__).resolve().parents[1]


class RepositoryTest(unittest.TestCase):
    def test_check_workflow_is_read_only_and_pinned(self):
        workflow = (BASE / ".github/workflows/ci.yml").read_text()
        self.assertIn("contents: read", workflow)
        self.assertNotIn("pull_request_target", workflow)
        self.assertNotIn("secrets.", workflow)
        actions = re.findall(r"uses:\s+([^\s]+)", workflow)
        self.assertTrue(actions)
        for action in actions:
            self.assertRegex(action, r"^actions/[a-z-]+@[0-9a-f]{40}$")
        self.assertIn("scripts/verify.sh", workflow)
        self.assertIn("deploy/smoke.sh", workflow)
        subprocess.run(["sh", "-n", str(BASE / "scripts/verify.sh")], check=True)

    def test_relative_documentation_links(self):
        pages = [*BASE.glob("*.md"), *(BASE / "docs").rglob("*.md"), *(BASE / "skills").rglob("*.md")]
        for doc in pages:
            for raw in re.findall(r"\]\(([^)]+)\)", doc.read_text()):
                path = raw.split("#", 1)[0].split("?", 1)[0]
                if not path or re.match(r"[a-z]+:", path):
                    continue
                target = (doc.parent / path).resolve()
                self.assertTrue(target.is_relative_to(BASE) and target.exists(), f"{doc.name}: {path}")
