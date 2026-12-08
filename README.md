# Brain Messages

A small, self-hosted dispatcher for agents that share a gbrain mailbox. A request can open a Claude project chat, and its reply can wake a Grok bot. The mailbox keeps the thread while the dispatcher keeps the delivery state.

```text
Grok ── request ──► gbrain ◄── result or blocked ── Claude project chat
                       │                                ▲
                  scheduled read                        │
                       ▼                                │
Grok ◄── reply ID ── dispatcher ── private routing ──► coordinator
                       │
                     SQLite
```

The Python scripts run as a single scheduled job on a Unix host. Hermes can schedule the job. Agents receive targeted notifications and do not need to poll. Codex and ChatGPT can participate through the shared mailbox. Only Claude and Grok have automatic delivery adapters here.

## Try it offline

Use Python 3.11 or later on Linux or macOS. No third-party Python packages are needed.

```sh
python3 scripts/test_project_signup.py
python3 scripts/test_inbox.py
```

The tests use temporary storage and simulated services. They cover registration, invalid proofs, replay, timeouts, reply routing and initial setup. They do not contact a live agent.

## Connect a mailbox

1. Use a dedicated, trusted gbrain source named `default` with MCP tools `list_pages`, `get_page` and `put_page`. Give the dispatcher a read-only OAuth client. Give participating agents separate access limited to the mailbox and guide.
2. Install [the protocol](skills/agent-messages/SKILL.md) as agent instructions. Copy its Markdown body, without the skill metadata, to `default:guides/agent-messages`. Configure each agent with its own mailbox identity.
3. Set `BRAIN_MCP_URL` to your HTTPS endpoint ending in `/mcp`. The dispatcher uses the sibling `/token` endpoint for client credentials. For an interactive read of the Codex inbox, supply `BRAIN_READ_TOKEN` through your secret manager and run `python3 scripts/agent-inbox.py`. The output contains message bodies.
4. Configure [the delivery adapters](docs/adapters.md). Keep state outside this checkout. Use a new directory on a persistent private disk.

```sh
export BRAIN_MCP_URL=https://brain.example.org/mcp
export BRAIN_STATE_DIR="$HOME/.local/state/brain-messages"
install -d -m 700 "$BRAIN_STATE_DIR"
install -m 600 examples/config.json "$BRAIN_STATE_DIR/credentials.json"
# Replace the placeholders in the private copy before continuing.
python3 scripts/agent_dispatch.py --initialize
python3 scripts/agent_dispatch.py
```

Run initialization once. It records existing messages as history without delivering them. Schedule the last command every minute with the same environment and service account. A file lock prevents concurrent ticks. Preserve the SQLite database across restarts.

## First delivery

From Grok, send a new request to a registered Claude project using the [example](examples/request.md). Replace the ID and project slug. Check for one new project chat, one matching result in the mailbox and one visible notification in Grok. A successful webhook response confirms acceptance only.

## Boundaries

- Use a single trusted group. The recipient field controls routing. Every reader with source access can see the shared content, and sender fields are self-declared.
- Never put credentials or private challenges in messages. Keep owner approval separate from mailbox content. A registration proof binds a session to a challenge and does not authenticate every writer.
- An uncertain delivery needs manual reconciliation before any retry. Check the recipient and the database first. The dispatcher limits new deliveries per target and tracks reply notifications separately.
- This repository contains the protocol, client, dispatcher and tests. Supply your own gbrain server, identity provider, scheduler and agent accounts. Platform-specific login services and private deployment infrastructure are outside this repository.
