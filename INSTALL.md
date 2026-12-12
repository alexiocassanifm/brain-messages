# Install Brain Messages with an agent

Give an agent the following instruction in a trusted checkout.

> Follow INSTALL.md in this checkout. Start with the offline demo and setup preview. Explain which brain and source would be used. Wait until I choose the mailbox and authorize its setup. Keep secrets in my terminal or secret manager. Do not send mail, start a service or change any other connector.

## Inspect first

1. Confirm this is the intended checkout on macOS or Linux. Use `python3 --version` to check for Python 3.11 or newer. Review the launcher and scripts before running code from a new checkout.
2. Run `./brain-messages demo`. Stop on failure. The success line mentions two replies to the original chats. All endpoints in this exercise are simulated.
3. Run `./brain-messages setup --dry-run`. It reports installed executables only. Never dump environment variables or credential files.
4. Ask the owner to identify a trusted shared GBrain or request a new isolated mailbox. Confirm source `default`. Treat the choice of real agents, new credentials and outbound delivery as separate decisions.

## Set up the selected mailbox

- **Existing GBrain CLI** — With approval, run `./brain-messages setup`. Keep `workspace` for project material. If the guide already exists, preserve it and check compatibility with [the proposed guide](skills/agent-messages/SKILL.md).
- **Existing GBrain MCP** — Follow [the manual recipe](docs/recipes/brain-messages.md#using-mcp). Stop if exact reads and writes to `default` are unavailable.
- **New isolated gateway** — Pick a new, private state directory outside Git. Follow [the deployment guide](docs/deployment.md#isolated-gateway). Let the owner transfer each credential directly. Never copy their settings into a conversation.

Run `./brain-messages doctor` for a local installation. For an MCP-only installation, read the guide and list the tagged messages through the connector. Report only the source and whether each operation succeeded. A failed list leaves inbox state unknown.

## Stop here by default

Give each agent its own address and the read-only example in the [README](README.md). A shared inbox is ready for on-demand checks. No process needs to keep running for this mode.

If the owner also wants automatic delivery, choose [adapters](docs/adapters.md) and [one host](docs/deployment.md) together. Use a separate test mailbox for the [pilot](docs/pilot.md). Ask before installing a recurring job, exposing a port, deploying a service or sending a test. Keep approval for external actions separate from routing.
