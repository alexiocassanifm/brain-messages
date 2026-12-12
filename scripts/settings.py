"""Configuration belongs to the operator, outside the checkout."""
import json
import os
from pathlib import Path
import stat

import adapters
import journal


def private(root, create=False):
    if create:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink() or not root.is_dir() or root.stat().st_mode & 0o077:
        raise RuntimeError("Choose a private BRAIN_STATE_DIR with permissions 0700.")


def location(root):
    return Path(os.environ.get("BRAIN_CONFIG_FILE", root / "credentials.json"))


def configured(root):
    return "BRAIN_CONFIG_JSON" in os.environ or location(root).exists()


def validate(config):
    if not isinstance(config, dict):
        raise ValueError("Expected a JSON configuration object")
    if config.get("reader", "mcp") not in ("cli", "mcp", "gateway"):
        raise ValueError("Choose reader cli, mcp or gateway")
    if type(config.get("cloud", False)) is not bool:
        raise ValueError("cloud must be a boolean")
    journal.bounded(config, "hourly_limit", 12, 1, 10000)
    journal.bounded(config, "batch_size", 1, 1, 100)
    journal.bounded(config, "reconcile_seconds", 21600, 60, 604800)
    journal.bounded(config, "interval", 60, 2, 3600)
    for target, hook in adapters.hooks(config).items():
        adapters.validate_hook(target, hook)
    return config


def load(root):
    private(root)
    raw = os.environ.get("BRAIN_CONFIG_JSON")
    if raw is not None:
        if location(root).exists() or "BRAIN_CONFIG_FILE" in os.environ:
            raise RuntimeError("Use one configuration source. A file and BRAIN_CONFIG_JSON are both set.")
    else:
        path = location(root)
        if not path.exists():
            raise RuntimeError("Missing credentials.json. Run configure or supply private settings.")
        if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode) or path.stat().st_mode & 0o077:
            raise RuntimeError("Use a private regular credentials.json file with permissions 0600.")
        raw = path.read_text()
    try:
        return validate(json.loads(raw))
    except json.JSONDecodeError:
        raise ValueError("Invalid credentials JSON. Check syntax without sharing its contents.") from None


def write(root, config):
    private(root, create=True)
    validate(config)
    if configured(root) or "BRAIN_CONFIG_FILE" in os.environ:
        raise RuntimeError("Settings already exist or are externally managed. No settings overwritten.")
    with os.fdopen(os.open(location(root), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as out:
        json.dump(config, out)
