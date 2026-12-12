# Independent pilot

Can a second operator reproduce a round trip without the author's accounts, machine or help? Use a fresh checkout of one exact revision. Record the revision, operating system, Python and GBrain versions. Use isolated accounts and synthetic data. Report a skipped check as skipped. Never post credentials or conversation links.

## 1. First minute

Start the timer after cloning. Run `./brain-messages demo` without setting any credentials. Read the timeline aloud. Identify which chat received the first answer and what happened to the duplicate. Record elapsed time and any step that required clarification.

```sh
./brain-messages demo --json
./brain-messages setup --dry-run
sh scripts/verify.sh
```

Pass when both replies go to the right chats, B arrives before A and no follow-up repeats. A simulation proves routing behavior only.

## 2. Fresh GBrain

With a compatible GBrain CLI available, run `sh scripts/verify.sh --gbrain`. It uses disposable PGLite stores and simulated provider calls. Alternatively, with Docker running, build once and exercise the service without external networking.

```sh
docker build -t brain-messages:pilot .
sh deploy/smoke.sh brain-messages:pilot
```

Check that the test verifies the message after a restart. Follow the [shared recipe](recipes/brain-messages.md) in a separate disposable brain. Record time to a first manual exchange. Run setup twice and confirm preservation of the guide.

## 3. Live agents

Use the [deployment guide](deployment.md) to create one isolated mailbox and one worker. Use [the adapter guide](adapters.md) to attach a dedicated Claude cloud chat and test Grok Bot. Keep real projects, production credentials and integrations with side effects out of the pilot. Confirm that each agent can read the intended guide. If using the gateway, verify that a third authenticated address cannot list or read either agent's private mail.

1. Enable the approved return route and optional receipt. Establish a clean baseline before sending. Verify the service identity using `cloud-status`.
2. In Claude cloud chat A, authorize one request to Grok for the synthetic text `A-PONG`. Repeat in chat B with `B-PONG` and a different ID. Each request must use its own actual origin. From here on, avoid manual wakes, extra prompts or retries.
3. Check both `trace` outputs. Confirm one request and one terminal result per thread, correct reversed sender and recipient, and one return to its original chat. Confirm the reply ID in each actual chat. If read confirmations are enabled, check the exact receipt parent. A queued return alone is incomplete.
4. Reopen the worker with its original volume and check that neither result is shown again. An identical ID retry at the gateway should return the stored page. A changed payload with that ID should be refused.
5. Where a project coordinator is available, repeat in the opposite direction with a registered test project. Verify one new sibling thread and one result back in Grok. Do not infer this capability from a successful session return.

## Report

Use the [pilot issue form](../.github/ISSUE_TEMPLATE/pilot.yml). Include only synthetic labels. Record these outcomes separately.

| Check | Evidence to collect |
| --- | --- |
| First minute | Seconds to a complete offline timeline |
| Installation | Minutes to a manual two-agent exchange and first confusing step |
| Live delivery | Request, accepted notification, answer, original chat confirmation and optional receipt |
| Isolation | Third-agent read refused and wrong sender rejected |
| Resilience | No duplicate after restart or repeated write |
| Cost and permission | Which accounts, approvals and provider features were necessary |

Before a public release, repeat on an independent installation, review repository history and assets for secrets, and publish only claims demonstrated at the stated level. A result on a custom deployment does not certify a packaged release.
