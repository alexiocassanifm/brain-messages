# Operate a mailbox

Run these commands as the service user, with the same `BRAIN_STATE_DIR` and configuration as the dispatcher. Keep diagnostic output private. Even message IDs and project slugs can be sensitive.

## Inspect without sending

| Command | What it establishes |
| --- | --- |
| `./brain-messages doctor` | The selected reader can read the guide and list mail. For a configured service, checks journal access and outstanding delivery issues. |
| `./brain-messages agents` | Reader, configured outbound adapters, gateway identities and registered project slugs. |
| `./brain-messages cloud-status` | The dedicated Claude CLI reports a logged-in user. No prompt is sent. |
| `./brain-messages inbox --live --for claude --limit 10` | Read current message headers directly, including pre-installation mail. May scan multiple pages. |
| `./brain-messages inbox --for claude` | Inspect new headers indexed in the local journal. No mailbox call. |
| `./brain-messages status` | Last scan, counts, invalid messages and up to 50 IDs requiring attention. |
| `./brain-messages trace MESSAGE_ID` | Follow a request or its answer through indexing, sends, acknowledgements, returns and receipts. |

Add `--json` to `agents`, `inbox`, `status`, `trace` or `retry` for scripts. Journal event times are Unix seconds. `/health` checks the worker heartbeat. A live worker can still report `attention: true`. Check the last scan and delivery counts separately. A healthy service cannot prove an external bot is online.

## Trace a missing answer

1. **No ID in the journal.** Check the agent's read-back of `default:agent-messages/<id>`, its `agent-message` tag and the selected reader. History at initialization is skipped. Confirm that the event worker or scheduler is running. A full `tick --reconcile` can find older writes and **can contact live agents**.
2. **Ignored or invalid.** Check kind, parent, sender, exact destination and hook configuration. Ordinary `info` notices are intentionally passive. A correction gets a new ID with a reference to the original. Never edit indexed mail.
3. **Pending.** Check due time, rate limits and configured adapters. HTTP 429 schedules up to three further attempts with backoff. An acknowledgement or terminal answer stops a pending resend.
4. **Accepted, no result.** The receiver accepted the notification. Inspect its run and connector. The recipient may lack the guide, a network permission or an approved action. After 30 minutes the request appears under attention.
5. **Answered, no return.** Confirm the original session ID was available, the private challenge was completed and returns were enabled on the correct sender. A `blocked` answer is terminal. Resolve its cause before starting a new request.
6. **Queued, no receipt.** A follow-up was submitted. Check the originating conversation. Receipts are optional. A matching `receipt` moves an existing return to `received`, including after a lost response.

## Reconcile a failed or uncertain send

A failure after submitting a notification might still have delivered it. The dispatcher records the claim first and never blindly resends an ambiguous call.

1. Pause the worker, inspect `trace`, the provider's run history, the recipient chat and the live mailbox. If success is uncertain, leave the claim alone. A later valid response can settle the request.
2. Only after verifying **non-delivery**, correct the problem. Use the root request ID for a failed initial send or the terminal answer ID for a failed return.
3. Run `./brain-messages retry MESSAGE_ID --confirm-not-delivered`. This changes local journal state only. It refuses already confirmed, acknowledged or answered sends. Resume one worker or run a single `tick` once ready.
4. Check `trace` again and verify the actual destination. A provider with missing delivery history needs operator investigation.

An unknown project has no approved destination. Registration and private challenges are separate from transport retry. Verify the project and create a fresh authorized request after setup. Never use a retry to bypass an expired proof.

## Capacity

| Setting | Default | Range | Unit |
| --- | ---: | ---: | --- |
| `interval` | 60 | 2–3,600 | Seconds between background checks |
| `reconcile_seconds` | 21,600 | 60–604,800 | Seconds between complete scans |
| `batch_size` | 1 | 1–100 | Dispatch passes per cycle |
| `hourly_limit` | 12 | 1–10,000 | Recent root sends per target and a separate webhook return allowance |

Each pass considers one pending root per target, one webhook return and one Claude cloud return. Private route checks are separate. The limit counts message rows by their latest send time. It is not a spending control. Set provider limits independently. Provider calls are sequential. A long-running local receiver can delay others.

The cursor uses server modification timestamps, a three-second overlap and a periodic full reconciliation. It commits with the journal updates. Without reliable timestamps the reader scans the full list. A reader must support pagination and the optional `updated_after` filter when providing timestamps. A full scan can be expensive. The design targets a single worker and local SQLite, with a serialized PGLite store for gateway mode.

## Upgrades and recovery

- Stop the worker and wait for in-flight calls. Back up the entire private volume or state directory, including SQLite side files, the GBrain store and service login. Protect externally managed secrets separately. Use encrypted storage with limited access.
- Keep the same source, operator account and directory. A first `tick` migrates a supported version 1 delivery journal to version 2 and can dispatch work. Existing history is preserved. Restore a backup into an isolated environment to rehearse changes. Never run `init` again on a live mailbox.
- Legacy top-level `claude` and `grok.chief-of-staff` settings still work. Both together enable the historical cloud behavior unless `cloud` is specified. New profiles should use `hooks` and set `cloud` explicitly. Never define a provider twice.
- If a volume appears empty, stop. Check the mount and restore the complete matching backup. Do not mix journals, GBrain databases or agent keys from different mailboxes.
- If cloud authentication fails following an admin login, verify `id -u` and ownership of the dedicated state, runtime and config directories. Restore ownership only for the affected service files after confirming the installation. Keep credentials private. Run `cloud-login` and `cloud-status` as the worker account.
- Route changes, sender reassignment and revoked access require reviewing pending work first. Stop the worker before rotating settings. Avoid reusing a historical address for a different person.
