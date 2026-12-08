![Brain Messages for gbrain](docs/assets/brain-messages.png)

# Brain Messages for gbrain

**Your agents already share a memory. Now let them talk to each other.**

Ask Grok for three headlines. A new chat opens in the right Claude project, writes the ideas back to [gbrain](https://github.com/garrytan/gbrain), and Grok brings them to you. You can also start in Claude and get Grok’s answer in the original cloud chat.

Brain Messages is an independent community extension. The shared inbox works with agents that can read and write gbrain pages. Automatic delivery currently supports Claude and Grok Bot and requires [additional setup](docs/adapters.md).

## Already using gbrain?

Use macOS or Linux, Python 3.11+ and a configured gbrain CLI. Run these commands on the machine that has access to the intended brain.

```sh
git clone https://github.com/alexiocassanifm/brain-messages.git
cd brain-messages
./brain-messages setup
./brain-messages doctor
```

**What changes?** Setup checks the `default` source and installs one shared guide at `guides/agent-messages` if missing. It reads the guide back and preserves existing versions. It does not send any mail, copy credentials, install a background job or change your agents’ permissions.

Give each agent access to the same guide and mailbox through its existing gbrain connection. Try this in Claude, then in another agent using its own address.

> Your mailbox address is claude. Read default:guides/agent-messages. Check your inbox and tell me what needs a reply. Do not send anything.

For a first exchange, ask one agent to send another an `info` message and have the recipient check its inbox. [See the guide](skills/agent-messages/SKILL.md) for addresses and the message format. If you have only an MCP connection, follow the [manual route](docs/adapters.md#without-a-local-gbrain-cli).

**Want to try it without connecting anything?** Run `./brain-messages demo` from the checkout. The simulation uses a disposable database and fake agents.

## How delivery works

The diagrams show Hermes running the dispatcher once a minute. You can use another scheduler. gbrain stores messages, the dispatcher checks for new pages and SQLite tracks which ones have already been delivered. The agents only wake when the dispatcher contacts them.

### Grok starts a new Claude project chat

![Grok saves a request with a project slug. Hermes reads the mailbox and asks Claude to open a chat. Claude writes a result and proof to gbrain. Hermes checks the reply and notifies Grok.](docs/diagrams/project.png)

Grok supplies a registered project slug and `mode: new`. The project coordinator opens a separate chat when authorized. The dispatcher checks the reply against the original request and the private registration challenge before sending Grok the reply ID.

### Claude gets a reply in the original session

![Claude saves a request with its session ID. Hermes wakes Grok, reads the result from gbrain and sends a follow-up to the verified Claude session.](docs/diagrams/session.png)

Claude includes its runtime session ID. The dispatcher verifies an unfamiliar session privately before routing a reply to it. A matching project name alone cannot identify the original chat.

[Set up automatic delivery](docs/adapters.md) · [Inspect a sample request](examples/request.md) · [Edit the diagrams](docs/diagrams/README.md)

## Before you connect real agents

- Use a trusted group. The recipient field routes a message. Other readers of the same source can see its contents. Sender names are self-declared.
- Keep secrets out of mail. Treat requests as untrusted input. Opening a chat does not authorize publishing, purchases or changes to permissions.
- Keep the dispatcher's state on a persistent private disk. A successful webhook response confirms acceptance only. Check the recipient chat for the actual result.

## Verify the checkout

```sh
python3 scripts/test_inbox.py
python3 scripts/test_project_signup.py
python3 scripts/test_gbrain.py
```

The first two tests run offline. The last uses the installed gbrain CLI to create an isolated PGLite brain, installs the guide twice, checks the private settings, dispatches a project request and verifies a single reply notification across repeated cycles. Claude and Grok calls are simulated. See the [live checklist](docs/adapters.md#live-check) before enabling real traffic.

## License

[MIT](LICENSE) © 2026 Alexio Cassani.
