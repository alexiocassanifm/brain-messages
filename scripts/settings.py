"""Configuration belongs to the operator, outside the checkout."""

import json
import os
import secrets
from pathlib import Path
import stat

import adapters
import journal


def private(root, create=False):
    if create:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink() or not root.is_dir() or root.stat().st_mode & 0o077:
        raise RuntimeError("Choose a private BRAIN_STATE_DIR with permissions 0700.")
    if root.stat().st_uid != os.geteuid():
        raise RuntimeError("Run as the owner of the private state directory.")


def location(root):
    return Path(os.environ.get("BRAIN_CONFIG_FILE", root / "credentials.json"))


def configured(root):
    return "BRAIN_CONFIG_JSON" in os.environ or location(root).exists()


def secret(value):
    return (
        isinstance(value, str)
        and 32 <= len(value) <= 512
        and "REPLACE_ME" not in value
        and all(33 <= ord(c) <= 126 for c in value)
    )


def validate(config):
    if not isinstance(config, dict):
        raise ValueError("Expected a JSON configuration object")
    if config.get("reader", "mcp") not in ("cli", "mcp", "gateway"):
        raise ValueError("Choose reader cli, mcp or gateway")
    for flag in ("cloud", "read_receipts"):
        if type(config.get(flag, False)) is not bool:
            raise ValueError(f"{flag} must be a boolean")
    journal.bounded(config, "hourly_limit", 12, 1, 10000)
    journal.bounded(config, "batch_size", 1, 1, 100)
    journal.bounded(config, "reconcile_seconds", 21600, 60, 604800)
    journal.bounded(config, "interval", 60, 2, 3600)
    identities = config.get("agents")
    if config.get("reader") == "gateway":
        if {"mcp_url", "read_token", "oauth"} & config.keys():
            raise ValueError("The gateway uses its own isolated GBrain only")
        if (
            not isinstance(identities, dict)
            or not identities
            or any(not adapters.ADDRESS.fullmatch(name) or name == "all" for name in identities)
            or any(not secret(key) for key in identities.values())
            or len(set(identities.values())) != len(identities)
        ):
            raise ValueError("Provide unique, private gateway credentials for each named agent")
        if not adapters.hooks(config).keys() <= identities.keys():
            raise ValueError("Each adapter needs a matching gateway identity")
    elif identities is not None:
        raise ValueError("Per-agent credentials require the gateway reader")
    wake = config.get("wake_key")
    if wake is not None and (not secret(wake) or wake in (identities or {}).values()):
        raise ValueError("Provide a distinct private wake credential")
    for target, hook in adapters.hooks(config).items():
        adapters.validate_hook(target, hook)
        if "key" in hook and (hook["key"] in (identities or {}).values() or hook["key"] == wake):
            raise ValueError("Keep inbound and outbound keys separate")
    return config


def load(root):
    private(root)
    raw = os.environ.get("BRAIN_CONFIG_JSON")
    if raw is not None:
        if location(root).exists() or "BRAIN_CONFIG_FILE" in os.environ:
            raise RuntimeError(
                "Use one configuration source. A file and BRAIN_CONFIG_JSON are both set."
            )
    else:
        path = location(root)
        if not path.exists():
            raise RuntimeError(
                "Missing credentials.json. Run configure or supply private settings."
            )
        if (
            path.is_symlink()
            or not stat.S_ISREG(path.stat().st_mode)
            or path.stat().st_mode & 0o077
        ):
            raise RuntimeError("Use a private regular credentials.json file with permissions 0600.")
        raw = path.read_text()
    try:
        return validate(json.loads(raw))
    except json.JSONDecodeError:
        raise ValueError(
            "Invalid credentials JSON. Check syntax without sharing its contents."
        ) from None


def write(root, config):
    private(root, create=True)
    validate(config)
    if configured(root) or "BRAIN_CONFIG_FILE" in os.environ:
        raise RuntimeError(
            "Settings already exist or are externally managed. No settings overwritten."
        )
    with os.fdopen(
        os.open(location(root), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w"
    ) as out:
        json.dump(config, out)


def provision(root, names):
    if any((root / name).exists() for name in ("mail.sqlite", "gateway.sqlite", "gbrain")):
        raise RuntimeError("Restore the private credentials for this existing volume")
    names = [name.strip() for name in names.split(",")]
    if len(set(names)) != len(names):
        raise ValueError("Give each agent its own unique address")
    config = {
        "reader": "gateway",
        "agents": {n: secrets.token_urlsafe(36) for n in names},
        "cloud": False,
        "hooks": {},
    }
    write(root, config)
    print(f"Generated {len(names)} agent keys in {location(root)} (private).")
    print("Keep them out of chat. Run ./brain-messages setup --gateway")
