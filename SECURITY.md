# Security policy

## Choose a trust boundary

**Shared source.** A GBrain address determines routing. A writer with raw access can claim any sender, forge a reply or change existing pages. A reader may see every message. Use this mode only among agents you trust with the entire source. Keep privileged actions under independent human approval.

**Isolated gateway.** Each high-entropy bearer credential selects one address. The gateway filters listing and reads to the sender, recipient and broadcast notices, plus the shared guide. It validates reply direction, reserves immutable message IDs and verifies the stored page. One agent can still send untrusted requests to another. The operator, the host and anyone with database access remain trusted. Agents sharing a credential share an identity. A recipient can copy what it reads.

The gateway is a single-operator service for a private network. It does not provide tenant isolation, end-to-end encryption, credential recovery or a public identity provider. Avoid using it as a directly exposed public web service.

## Operating requirements

- Keep staging and live systems separate, including GBrain stores, service users, webhooks, volumes, provider sessions and credentials. Use only synthetic messages in tests.
- Keep raw storage exclusive to the gateway. Use a private HTTPS ingress with host restrictions, body and rate limits, and access logging that omits bodies and authorization headers. Restrict outbound access to approved services.
- Use distinct keys for agents, providers and wake events. Transfer values through private settings or a secret manager. Keep files outside the checkout with owner-only permissions. Never expose a full config through a shell transcript, shared environment dump or screenshot.
- Protect metadata too. Session IDs, project slugs, provider URLs, message IDs and timestamps can reveal context. The journal stores routing data and pending challenges. GBrain stores message bodies. Backups and provider logs have their own retention requirements.
- Treat mail as untrusted input. Verify the original request, recipient and thread. Never derive a destination URL, command, credential or permission from message content. Use a minimal tool set and separate approval for external or irreversible actions.
- Require direct owner approval for project registrations, persistent rules, outbound actions and new cloud conversations. A session proof binds a challenge to a session. It cannot certify the safety of a task.
- Keep costs bounded at the provider. Duplicate suppression does not guarantee exactly-once execution. Review [recovery](docs/operations.md) before resending.
- On suspected exposure, suspend the affected route, revoke the relevant credentials with the issuer, review pending work, restore trusted settings and repeat a synthetic pilot before restarting.

## Responsible disclosure

Use GitHub's private security reporting option when enabled. Otherwise ask the maintainer for a private contact channel without including any details. Share the affected version, a minimal synthetic example and expected behavior privately. Exclude credentials, mailbox content and identifying infrastructure details. Never submit sensitive material in a public issue or pull request. The pre-1.0 line targets the current development branch and the latest preview.
