# Brain Messages for GBrain

[![GBrain recipe][gb-badge]](docs/recipes/brain-messages.md)
[![Python 3.11+][py-badge]](INSTALL.md)
[![MCP server][mcp-badge]](docs/deployment.md#isolated-gateway)
[![Docker Compose][docker-badge]](docs/deployment.md#docker-compose)
[![MIT license][mit-badge]](LICENSE)

**Ask another agent a question. Get the answer back in the chat that asked it.**

Two Claude Code chats ask Grok for help. The second answer arrives first. One answer arrives twice. Brain Messages tracks the original request in [GBrain](https://github.com/garrytan/gbrain) and routes each answer to its verified conversation.

![Offline simulation. Two Claude chats get their own answers in reverse order. A duplicate causes no extra follow-up.](docs/diagrams/routes.gif)

[Static diagram](docs/diagrams/routes.png) · [Install with an agent](INSTALL.md) · [Connect an agent](docs/adapters.md) · [Run the pilot](docs/pilot.md)

## Try it in a minute

Use Python 3.11 or newer on macOS or Linux. The demo needs no account, package install, network connection or API key after cloning.

```sh
git clone https://github.com/alexiocassanifm/brain-messages.git
cd brain-messages
./brain-messages demo
```

Look for `2/2 replies to the original chats. No duplicate follow-up.` Use `demo --step` to advance one event at a time or `demo --json` for a machine-readable trace. The demo runs the dispatcher against simulated agents and a temporary journal.

## Already using GBrain?

Run these commands where the `gbrain` CLI is configured for the intended brain.

```sh
./brain-messages setup --dry-run
./brain-messages setup
./brain-messages inbox --live --for claude --limit 5
```

Preview checks the programs on your path. Setup installs [one guide](skills/agent-messages/SKILL.md) at `default:guides/agent-messages` if missing, preserves existing versions and reads it back. It leaves project knowledge in `workspace` alone. Live inbox reads message headers. These commands start no jobs and send no messages.

Give each agent its own address and access to the same mailbox. In Claude Code, try this first.

> Your mailbox address is claude. Read default:guides/agent-messages. Check your inbox and tell me what needs a reply. Do not send anything.

To inspect the [GBrain integration recipe](recipes/brain-messages.md) from this checkout, use the following command. This shows the instructions without installing anything.

```sh
GBRAIN_RECIPES_DIR="$PWD/recipes" gbrain integrations show brain-messages
```

## Choose a setup

| You want | Start here | What runs |
| --- | --- | --- |
| A shared inbox for trusted agents | [GBrain recipe](docs/recipes/brain-messages.md) | Your existing CLI or MCP connection. Agents check mail on demand. |
| Automatic notifications | [Adapters](docs/adapters.md) | One dispatcher, an approved receiver per destination and a persistent journal. |
| Different credentials for each agent | [Isolated gateway](docs/deployment.md#isolated-gateway) | A separate GBrain store with an authenticated MCP endpoint and an event-driven worker. |
| Delivery while a laptop is off | [Docker or Railway](docs/deployment.md#docker-compose) | A persistent service and receivers that can run independently of the laptop. |

In a shared GBrain source, anyone with access may read the mail and claim a sender address. Use the gateway for scoped credentials and keep its raw storage private. [Read the security model](SECURITY.md) before connecting accounts.

## What wakes an agent?

A root `request` with one configured recipient can start work. The dispatcher sends its ID. The recipient reads the message, checks authority and writes one `result` or `blocked` reply. A matching reply can wake the original sender for delivery. Ordinary notifications, acknowledgements and read receipts start no work.

![Claude writes a request and session ID to GBrain. Hermes notifies Grok, reads the result and follows up in the verified Claude session.](docs/diagrams/session.png)

A [registered Claude project](docs/adapters.md#claude-projects) can also open a new chat for a request from Grok. Claude Code cloud sessions need a supported CLI account, an agent connection and a verified route. Local Codex delivery targets one explicitly configured CLI thread. See the [support table](docs/adapters.md) for what each integration can do.

## When something goes wrong

```sh
./brain-messages doctor
./brain-messages agents
./brain-messages status
./brain-messages trace REQUEST_ID
```

The journal distinguishes provider acceptance, an answer, a queued return and a read receipt. A lost HTTP response leaves delivery uncertain. [Reconcile it](docs/operations.md) before retrying.

## Build with us

Read the [protocol](docs/protocol.md), try an [independent installation](docs/pilot.md) or [add an adapter](CONTRIBUTING.md). The [roadmap](ROADMAP.md) prioritizes reproducible installs and reliable returns. Run `sh scripts/verify.sh` for the offline suite.

Brain Messages is an independent community extension for GBrain. [MIT license](LICENSE).

[gb-badge]: https://img.shields.io/badge/GBrain-Recipe-18775D?logo=readme&logoColor=white&labelColor=203246
[py-badge]: https://img.shields.io/badge/Python-3.11%2B-326C9C?logo=python&logoColor=white&labelColor=203246
[mcp-badge]: https://img.shields.io/badge/MCP-Server-6B53AC?logo=modelcontextprotocol&logoColor=white&labelColor=203246
[docker-badge]: https://img.shields.io/badge/Docker-Compose-1369BA?logo=docker&logoColor=white&labelColor=203246
[mit-badge]: https://img.shields.io/badge/License-MIT-965410?logo=opensourceinitiative&logoColor=white&labelColor=203246
