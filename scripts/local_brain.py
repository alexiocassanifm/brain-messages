"""Use the operator's installed gbrain CLI without copying its credentials."""
import json
import subprocess
from pathlib import Path

GUIDE = "guides/agent-messages"
SKILL = Path(__file__).resolve().parents[1] / "skills/agent-messages/SKILL.md"


def run(*args, content=None, missing_ok=False):
    try:
        p = subprocess.run(["gbrain", *args, "--source", "default", "--json"],
                           input=content, capture_output=True, text=True, timeout=90)
    except FileNotFoundError:
        raise RuntimeError("Install gbrain and make it available on PATH.") from None
    try:
        result = json.loads(p.stdout)
    except ValueError:
        raise RuntimeError(f"gbrain {args[0]} returned no valid JSON. Check gbrain --version and access.") from None
    if isinstance(result, dict) and result.get("code") == "page_not_found" and missing_ok:
        return None
    if p.returncode or isinstance(result, dict) and "error" in result:
        raise RuntimeError(f"gbrain {args[0]} failed. Check access to source default and try again.")
    return result


def call(name, **args):
    if args["source_id"] != "default":
        raise ValueError("Unexpected source")
    if name == "get_page":
        return run("get", args["slug"])
    if name == "list_pages":
        extra = ["--updated-after", args["updated_after"]] if args.get("updated_after") else []
        return run("list", "--tag", args["tag"], "--limit", str(args["limit"]),
                   "--offset", str(args["offset"]), "--sort", args["sort"], *extra)
    raise ValueError("Unsupported operation")


def read_guide():
    page = run("get", GUIDE, "--include-deleted", missing_ok=True)
    if page is not None and (page.get("source_id") != "default" or page.get("slug") != GUIDE
                             or page.get("deleted_at") or not page.get("compiled_truth")):
        raise RuntimeError("Guide is deleted, empty or in another source. Inspect it before setup.")
    return page


def setup():
    call("list_pages", source_id="default", tag="agent-message", limit=1, offset=0, sort="updated_desc")
    body = SKILL.read_text().split("---\n", 2)[2].strip()
    if read_guide() is None:
        run("put", GUIDE, content="---\ntype: guide\ntitle: Brain Messages\ntags: [agent-protocol]\n---\n\n" + body + "\n")
        page = read_guide()
        if not page or page["compiled_truth"].strip() != body:
            raise RuntimeError("Guide read-back differed. Inspect default:guides/agent-messages.")
        print("Installed and verified default:guides/agent-messages.")
    else:
        print("Existing guide kept. Review it against skills/agent-messages/SKILL.md before using it.")
    print("Ask each agent: Read default:guides/agent-messages and check my inbox without sending anything.")
    print("Optional automatic delivery: ./brain-messages configure")
