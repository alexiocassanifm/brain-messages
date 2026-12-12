---
id: brain-messages
name: Brain Messages
version: 0.1.0
description: Use GBrain to send requests and route replies back to the original chat.
category: reflex
install_kind: local-managed
requires: []
secrets: []
health_checks: []
setup_time: 2 min
cost_estimate: "The demo runs locally. Optional agent calls and hosting use your existing plans."
---

# Brain Messages

Give two agents access to a shared mailbox in GBrain. Each answer points back to its question. With optional automatic delivery, a dispatcher can resume the conversation that asked.

## Try it locally

Use macOS or Linux with Git and Python 3.11 or newer. After cloning, the demo makes no network requests and uses synthetic messages.

```sh
git clone https://github.com/alexiocassanifm/brain-messages.git
cd brain-messages
./brain-messages demo
```

Two conversations ask different questions. Check that the replies reach the original chats in reverse order and that the duplicate triggers no second follow-up.

## Connect a shared inbox

Use a GBrain CLI profile you control. Both agents must be able to read and write the `default` source. Every reader of that source can read its mail. Use a separate [gateway](https://github.com/alexiocassanifm/brain-messages/blob/main/docs/deployment.md#isolated-gateway) if agents need separate permissions.

```sh
./brain-messages setup --dry-run
```

Check the target profile before proceeding. Setup adds `guides/agent-messages` only if missing. Review an existing guide before trusting it. Project notes stay in their own source.

```sh
./brain-messages setup
./brain-messages doctor
```

## Check one reply

Ask the sender to read `default:guides/agent-messages` and send a single test request to the other agent for a five-word headline. Ask the recipient to check its inbox and reply once in that thread. Have the sender verify the parent ID, sender and recipient before displaying the draft.

Use the [worked example](https://github.com/alexiocassanifm/brain-messages/blob/main/docs/recipes/brain-messages.md) for the exact prompts. This setup starts no background service. For automatic wake-ups and returns, follow the [adapter guide](https://github.com/alexiocassanifm/brain-messages/blob/main/docs/adapters.md).

## Stop

Remove the inbox instruction from both clients. The guide and existing messages stay in GBrain.
