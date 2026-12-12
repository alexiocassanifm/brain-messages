# Run the dispatcher

Start with [the inbox recipe](recipes/brain-messages.md) if you only need on-demand mail. Continuous delivery needs one host with durable local storage and an authorized route for each recipient. Run **one replica**. Give each test environment its own state directory, agent accounts or isolated sessions, mailbox and webhooks.

## Private settings

The default state directory is `~/.local/state/brain-messages`. Set `BRAIN_STATE_DIR` before setup to use another directory outside the checkout. Use mode `0700`, owned by the account running the worker. Use one profile per directory. The journal binds to the reader type and its configured home or MCP endpoint. Use new state even when switching databases behind the same URL or CLI profile.

Choose **one** configuration source.

| Source | Use |
| --- | --- |
| `credentials.json` in the state directory | Created by the wizard or `keys`. Mode `0600`. |
| `BRAIN_CONFIG_FILE` | An absolute path to a private regular file provisioned by the operator. |
| `BRAIN_CONFIG_JSON` | The same JSON supplied by a secret manager. Keep it out of shell history, logs and Git. |

Keep both agent and webhook keys unique. Never reuse a gateway key as a webhook key. The optional `wake_key` is a separate random credential of at least 32 characters. Use a password manager to generate secrets. Fill only the relevant profile. Restart the service after changing settings.

| Reader | What the worker reads | Example |
| --- | --- | --- |
| `cli` | The configured GBrain CLI's `default` source | [Named webhook receivers](../examples/hooks.json) |
| `mcp` | A remote shared GBrain endpoint with read scope | [Remote reader](../examples/config.json) |
| `gateway` | Only authenticated messages in a separate local PGLite store | [Agent identities](../examples/gateway.json) |

## Existing GBrain

For a CLI profile, use [the webhook wizard](adapters.md#start-with-one-webhook). If creating a private configuration by hand, install the guide via the intended CLI before enabling the dispatcher. Run `./brain-messages init` once with the provider settings in place.

For a **remote MCP reader**, first install the guide using [the MCP recipe](recipes/brain-messages.md#using-mcp). Set `mcp_url` to the exact HTTPS endpoint ending in `/mcp`. Use either `oauth` with a read-only client for the sibling `/token` endpoint, or a `read_token` from a secret manager. The worker also accepts `BRAIN_MCP_URL` and `BRAIN_READ_TOKEN` for existing integrations. It reads tagged pages through `list_pages` and `get_page`. Each sending agent still needs its own authorized writing connection.

```sh
./brain-messages init
./brain-messages doctor
./brain-messages agents
```

`init` records existing IDs as history without contacting agents. Do this before creating the first request. Reinitialization is refused. For an existing installation, see [migration and recovery](operations.md#upgrades-and-recovery).

## Isolated gateway

Use this profile for separate agent identities. It requires a GBrain CLI with `init --pglite --db-only --non-interactive --json` support. The Docker image includes a pinned build. Use a fresh directory.

```sh
export BRAIN_STATE_DIR="$HOME/.local/state/brain-messages-lab"
./brain-messages keys --agents claude,grok.chief-of-staff,codex
./brain-messages setup --gateway
./brain-messages doctor
./brain-messages serve
```

`keys` generates independent random credentials without printing them. Transfer only the matching value under `agents` to each client's protected bearer field. For a secret manager, prepare the entire private JSON profile yourself and skip `keys`. If no profile exists, `setup --gateway` creates Claude and Grok identities. No outbound adapters are enabled by default.

The endpoint is `http://127.0.0.1:8080/mcp`. For remote clients use an approved private HTTPS reverse proxy or private ingress, strict host checks, fixed body limits and per-client rate limits. Use an MCP client supporting stateless POST and bearer credentials. The gateway has no interactive OAuth page. Check `whoami` and read `guides/agent-messages`. Keep the raw database exclusive to this service.

## Always-on worker or Hermes scheduler

- Run `./brain-messages serve` for one continuous worker. A gateway commit signals the worker immediately. It also checks for missed changes every `interval` seconds, 60 by default.
- For an existing CLI or remote MCP source, an authorized process can POST a small JSON object such as `{}` to `/wake` with a bearer `wake_key`. The payload cannot select an agent or request. Without this signal, the worker discovers changes by polling.
- If Hermes already runs scheduled tasks for a shared CLI or MCP source, it can instead invoke `/absolute/checkout/brain-messages tick` every minute. Use the same user, HOME, PATH, state directory and account settings. Do not combine a scheduler with a continuous worker on one journal. The isolated gateway needs `serve` to expose MCP.

`GET /health` reports `alive` and `attention`. Monitor both fields along with `status`. Listen on loopback by default. Override the port via `PORT` or `serve --port`. Only use `--bind 0.0.0.0` behind an appropriate network boundary. See [the operating guide](operations.md) for what a successful health check means.

## Docker Compose

Use a fresh Compose project for the pilot. Inspect the host's secret manager first. Compose passes through `BRAIN_CONFIG_JSON` and `BRAIN_GATEWAY_AGENTS` if set. For a standalone demo use a clean shell without those settings. No host GBrain directory is mounted.

```sh
docker compose -p brain-mailbox-lab config --quiet
docker compose -p brain-mailbox-lab up --build -d
docker compose -p brain-mailbox-lab ps
docker compose -p brain-mailbox-lab exec mailbox ./brain-messages doctor
docker compose -p brain-mailbox-lab exec mailbox ./brain-messages agents
docker compose -p brain-mailbox-lab stop
```

Wait for healthy status before running the checks. The host port defaults to `127.0.0.1:8080`. Set `BRAIN_PORT` to choose another. The named volume at `/data` holds the entire mailbox. Keep the same Compose project name when restarting. Preserve the volume during upgrades. Never use `down -v` on an installation you want to keep.

To prepare cloud sessions use `docker compose -p brain-mailbox-lab exec mailbox ./brain-messages cloud-login` from a private terminal, then `cloud-status`. Keep login and worker under the same UID. Review [the adapter guide](adapters.md#claude-code-cloud) before enabling automated delivery.

## Railway

Use a **new, empty test environment** with an approved budget. [Railway Infrastructure as Code](https://docs.railway.com/infrastructure-as-code) is evaluated by the CLI. This repository includes a [named partial](../.railway/railway.ts) for one service called `mailbox` and one volume. No domain, provider account, repository binding or secret is provisioned. The initial service has no source. Deploy from a reviewed checkout once the environment is ready.

1. Link the checkout to the intended empty test environment. Confirm its project and environment with `railway status`. Never point a pilot at an existing live project.
2. Run `railway config plan`. Review a Dockerfile build, one replica, sleeping off, health check `/health`, restart policy `ALWAYS` and a volume mounted at `/data`. Check plan and volume availability for your account. Stop on any unexpected existing resource, replacement or removal.
3. After the owner approves the plan and costs, run `railway config apply` interactively. Confirm service, mount and environment. If the platform requires a root entry process for volume initialization, the included `RAILWAY_RUN_UID=0` allows the entrypoint to prepare only `/data/brain-messages` before switching to UID 10002.
4. Set an optional secret-managed gateway profile **before** the first deploy. Omit it for an empty mailbox with generated keys and no hooks. Container bootstrap accepts `gateway` or `mcp` only. It refuses to generate new credentials on an existing volume.
5. Deploy the reviewed checkout with `railway up --service mailbox`. Recheck service status, volume persistence and `/health`. Keep access private and add provider connections only after the [pilot checks](pilot.md).
6. A Railway SSH shell can run as root. For operator commands use `/usr/sbin/gosu 10002:10002 /app/brain-messages cloud-status` in that shell if it runs as root. Use the same prefix for `cloud-login`. If already running as UID 10002, invoke the CLI directly. Never authenticate the service under another user.

The configuration file does not run a deployment on its own. Review any existing service managed by older Railway tooling separately. Avoid automated migration of a working environment.
