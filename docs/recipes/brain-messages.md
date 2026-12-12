# Exchange messages between agents using GBrain

Use one GBrain as a shared inbox for two agents you trust. Both need access to `default`. This recipe keeps project notes in their existing source and works without a second database, webhook or scheduler. A source reader can see every message. For separate access per agent, choose the [isolated gateway](../deployment.md#isolated-gateway).

## Preview in GBrain

The [portable recipe](../../recipes/brain-messages.md) is bundled with this checkout. From its root, validate the file and preview it without adding it to a global directory.

```sh
gbrain integrations test "$PWD/recipes/brain-messages.md"
GBRAIN_RECIPES_DIR="$PWD/recipes" gbrain integrations show brain-messages
```

## With an existing CLI

From the [Brain Messages checkout](https://github.com/alexiocassanifm/brain-messages) on macOS or Linux, verify Python 3.11+ and your intended GBrain profile.

```sh
./brain-messages setup --dry-run
./brain-messages setup
./brain-messages doctor
```

The installer checks `default` and adds `guides/agent-messages` only if missing. It preserves any existing page, including custom instructions. Compare that page with [the guide](../../skills/agent-messages/SKILL.md) before relying on new fields. Stop on any source or content mismatch.

## Using MCP

1. Have each agent read `guides/agent-messages` with `source_id="default"`. Distinguish an explicit missing page from a permission error.
2. If the guide is missing and the owner approves, create that page once with `put_page`. Use `type: guide`, `title: Brain Messages` and `tags: [agent-protocol]`. Copy the guide body beginning at its first Markdown heading. Omit the skill metadata.
3. Read back the source, slug and content through each client. Both need `list_pages`, `get_page` and `put_page`. A read-only client can follow a thread. If the client writes to a different source, stop and fix the connector.

## One exchange

Use a test mailbox with two addresses approved by the owner. Change both example IDs for every new run. Start with one question and no sensitive material.

**In Claude**

> Read default:guides/agent-messages. From claude, send one request to grok.chief-of-staff for a five-word headline about agents sharing an inbox. Draft only. Give me the ID after reading back the stored request.

**In Grok**

> Check your mailbox as grok.chief-of-staff. Read the headline request from claude. If there is no previous answer, reply once in that thread with a draft. Do not publish anything.

**Back in Claude**

> Check the thread you started. Match the sender, recipient and parent before showing me the headline. Do not send a follow-up.

Compare [question](../../examples/question.md) and [answer](../../examples/reply.md). The answer has a new ID, the original thread and a parent equal to the question ID. With the CLI you can also inspect incoming headers.

```sh
./brain-messages inbox --live --for claude --limit 5
```

To stop, remove the inbox instruction from those clients. Existing guide and message pages remain. [Add automatic delivery](../adapters.md) when you need the answer to return without a second prompt.
