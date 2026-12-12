from pathlib import Path
import json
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
        pages = [
            *BASE.glob("*.md"),
            *(BASE / "docs").rglob("*.md"),
            *(BASE / "recipes").rglob("*.md"),
            *(BASE / "skills").rglob("*.md"),
            *(BASE / "examples").rglob("*.md"),
            *(BASE / ".github").rglob("*.md"),
        ]
        for doc in pages:
            for raw in re.findall(r"\]\(([^)]+)\)", doc.read_text()):
                path = raw.split("#", 1)[0].split("?", 1)[0]
                if not path or re.match(r"[a-z]+:", path):
                    continue
                target = (doc.parent / path).resolve()
                self.assertTrue(
                    target.is_relative_to(BASE) and target.exists(), f"{doc.name}: {path}"
                )

    def test_discoverable_recipe_needs_no_privileges(self):
        recipe = (BASE / "recipes/brain-messages.md").read_text()
        start, metadata, guide = recipe.split("---", 2)
        self.assertFalse(start.strip())
        for field in ("id: brain-messages", "secrets: []", "health_checks: []"):
            self.assertIn(field, metadata.splitlines())
        self.assertIn("recipes/brain-messages.md", (BASE / "README.md").read_text())
        self.assertLess(
            guide.index("./brain-messages demo"), guide.index("./brain-messages setup --dry-run")
        )
        self.assertIn("./brain-messages doctor", guide)
        self.assertNotIn("gbrain integrations install", guide)

    def test_operator_routes_have_executable_examples(self):
        from harness import app
        import settings
        import envelopes

        for path in (
            "README.md",
            "INSTALL.md",
            "SECURITY.md",
            "CONTRIBUTING.md",
            "ROADMAP.md",
            "docs/adapters.md",
            "docs/deployment.md",
            "docs/operations.md",
            "docs/recipes/brain-messages.md",
            "docs/pilot.md",
            "docs/protocol.md",
        ):
            self.assertTrue((BASE / path).is_file(), path)
        for file in ("config.json", "gateway.json", "hooks.json"):
            body = (BASE / "examples" / file).read_text()
            replacements = {
                key: ("s" * 36 + str(i))
                for i, key in enumerate(sorted(set(re.findall(r"REPLACE_ME_[A-Z_]+", body))))
            }
            self.assertTrue(replacements)
            for key, value in replacements.items():
                body = body.replace(key, value)
            settings.validate(json.loads(body))
        for file in ("request.md", "question.md", "reply.md"):
            payload = envelopes.markdown((BASE / "examples" / file).read_text())
            envelopes.prepare(payload["from"], payload, {app.CLAUDE, app.GROK})

    def test_front_page_demo_is_an_animation_with_a_static_alternative(self):
        readme = (BASE / "README.md").read_text()
        self.assertIn("./brain-messages demo", readme[:1300])
        self.assertIn("docs/diagrams/routes.gif", readme)
        self.assertIn("docs/diagrams/routes.png", readme)
        binary = (BASE / "docs/diagrams/routes.gif").read_bytes()
        self.assertTrue(binary.startswith(b"GIF89a"))
        self.assertGreater(binary.count(bytes.fromhex("21f904")), 5)
        self.assertLess(len(binary), 2_500_000)
