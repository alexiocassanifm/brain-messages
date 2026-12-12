# Roadmap

The first audience is a GBrain owner working across more than one agent. The main question is whether a request can return to the exact conversation that started it, with enough evidence to diagnose a missing answer.

## Preview

- Offer a one-minute offline demonstration and a short installation path for an existing GBrain.
- Validate a second operator's setup independently. Track setup time, confusing steps and the first successful live exchange using the [pilot](docs/pilot.md).
- Maintain a clear distinction between an on-demand inbox, a provider trigger, a verified session return and a read confirmation.
- Keep the single-worker deployment recoverable. Exercise timeouts, duplicate messages, lost responses and restarts.

## Next experiments

- Compare provider versions and hosted account capabilities using redacted, reproducible fixtures. Prioritize adapters with an external maintainer and a clear test contract.
- Package a reviewed GBrain recipe and a deployable service template after a fresh hosted installation has been reproduced independently.
- Measure backlog age, store size and receiver latency under synthetic load. Use those measurements to decide whether bounded concurrency or a shared delivery queue is warranted.
- Explore additional verified session providers when they expose a reliable return address.

## Scope

GBrain remains the message store. A second backend needs a concrete use case and tests for the same trust and delivery guarantees. Public multi-tenant hosting, a standards body and autonomous permission escalation are outside the current scope.
