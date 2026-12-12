"""Use the operator's installed gbrain CLI without copying its credentials."""

import json
import os
import subprocess
from functools import partial
from pathlib import Path

GUIDE = "guides/agent-messages"
SKILL = Path(__file__).resolve().parents[1] / "skills/agent-messages/SKILL.md"


def isolated_environment(root):
    home = str(root / "gbrain")
    return dict(
        PATH=os.environ["PATH"],
        HOME=home,
        GBRAIN_HOME=home,
        GBRAIN_SOURCE="default",
        GBRAIN_NO_BANNER="1",
        GBRAIN_SKIP_STARTUP_HOOKS="1",
        LANG="en_US.UTF-8",
    )


def isolated(root):
    return partial(run, environment=isolated_environment(root))


def require_store(root):
    home = root / "gbrain"
    if home.is_symlink() or not (home / ".gbrain/config.json").is_file():
        raise RuntimeError(
            "Missing GBrain store. Run setup --gateway or restore the complete volume."
        )


def initialize(root):
    """The hosted service owns its PGLite store and never inherits an external database."""
    env = isolated_environment(root)
    home = Path(env["HOME"])
    if home.is_symlink():
        raise RuntimeError("The gateway needs a private GBrain directory")
    home.mkdir(mode=0o700, exist_ok=True)
    if not (home / ".gbrain/config.json").is_file():
        if (root / "gateway.sqlite").exists() or (root / "mail.sqlite").exists():
            raise RuntimeError(
                "Missing GBrain store for an existing journal. Restore the complete volume."
            )
        init = subprocess.run(
            ["gbrain", "init", "--pglite", "--db-only", "--non-interactive", "--json"],
            cwd=home,
            env=env,
            capture_output=True,
            timeout=180,
        )
        if init.returncode or not (home / ".gbrain/config.json").is_file():
            raise RuntimeError("Could not initialize an isolated PGLite brain")
    setup(isolated(root))


def run(*args, content=None, missing_ok=False, environment=None):
    try:
        p = subprocess.run(
            ["gbrain", *args, "--source", "default", "--json"],
            input=content,
            capture_output=True,
            text=True,
            timeout=90,
            cwd=environment["HOME"] if environment else None,
            env=environment or {k: v for k, v in os.environ.items() if not k.startswith("BRAIN_")},
        )
    except FileNotFoundError:
        raise RuntimeError("Install gbrain and make it available on PATH.") from None
    try:
        result = json.loads(p.stdout)
    except ValueError:
        raise RuntimeError(
            f"gbrain {args[0]} returned no valid JSON. Check gbrain --version and access."
        ) from None
    if isinstance(result, dict) and result.get("code") == "page_not_found" and missing_ok:
        return None
    if p.returncode or isinstance(result, dict) and "error" in result:
        raise RuntimeError(
            f"gbrain {args[0]} failed. Check access to source default and try again."
        )
    return result


def call(name, **args):
    if args["source_id"] != "default":
        raise ValueError("Unexpected source")
    if name == "get_page":
        return run("get", args["slug"])
    if name == "list_pages":
        extra = ["--updated-after", args["updated_after"]] if args.get("updated_after") else []
        return run(
            "list",
            "--tag",
            args["tag"],
            "--limit",
            str(args["limit"]),
            "--offset",
            str(args["offset"]),
            "--sort",
            args["sort"],
            *extra,
        )
    raise ValueError("Unsupported operation")


def read_guide(execute=run):
    page = execute("get", GUIDE, "--include-deleted", missing_ok=True)
    if page is not None and (
        page.get("source_id") != "default"
        or page.get("slug") != GUIDE
        or page.get("deleted_at")
        or not page.get("compiled_truth")
    ):
        raise RuntimeError("Guide is deleted, empty or in another source. Inspect it before setup.")
    return page


def setup(execute=run):
    execute(
        "list", "--tag", "agent-message", "--limit", "1", "--offset", "0", "--sort", "updated_desc"
    )
    body = SKILL.read_text().split("---\n", 2)[2].strip()
    if read_guide(execute) is None:
        execute(
            "put",
            GUIDE,
            content="---\ntype: guide\ntitle: Brain Messages\ntags: [agent-protocol]\n---\n\n"
            + body
            + "\n",
        )
        page = read_guide(execute)
        if not page or page["compiled_truth"].strip() != body:
            raise RuntimeError("Guide read-back differed. Inspect default:guides/agent-messages.")
        print("Installed and verified default:guides/agent-messages.")
    else:
        print(
            "Existing guide kept. Review it against skills/agent-messages/SKILL.md before using it."
        )
    print(
        "Ask each agent: Read default:guides/agent-messages and check my inbox without sending anything."
    )
    if execute is run:
        print("Optional automatic delivery: ./brain-messages configure")
