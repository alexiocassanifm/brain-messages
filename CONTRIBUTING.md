# Contributing to Brain Messages

Start with `./brain-messages demo --step`. Pick one small change with a concrete user outcome. The [roadmap](ROADMAP.md) and [good first issues](https://github.com/alexiocassanifm/brain-messages/labels/good%20first%20issue) are starting points. For security concerns use [private disclosure](SECURITY.md#responsible-disclosure).

## Local workflow

Use macOS or Linux with Python 3.11+. The offline runtime needs only the Python standard library. Run from the repository root.

```sh
sh scripts/verify.sh
python3 -B -m unittest discover -s tests -p test_adapters.py
git diff --check
```

Use `sh scripts/verify.sh --gbrain` to include tests against disposable PGLite stores. The [pilot](docs/pilot.md) covers Docker and real provider tests. A contributor never needs production credentials or a paid provider account to run offline checks. Do not attach real transcripts, screenshots of settings or customer data.

## Add an adapter

The shortest path for a service accepting `{"message_id":"…"}` is the generic [webhook configuration](examples/hooks.json). A provider with a different wire format can implement an encoder.

1. Document its receiver contract. Explain whether it can notify a bot, start a new chat or resume an exact session. Describe authentication, delivery acknowledgement and timeout behavior.
2. Add a test in [test_adapters.py](tests/test_adapters.py) with fake keys and a fixed timestamp. Include an invalid host, a duplicate ID and an ambiguous response. Confirm the failing test before implementing.
3. In [adapters.py](scripts/adapters.py) implement an encoder with the shape below and register it in `ENCODERS`. The example uses a fictional provider.

```python
def example(mid, key, now):
    return {"event": mid}, {"Authorization": "Bearer " + key}
```

4. Reuse URL validation, redirect refusal, stable idempotency keys and timeouts. Derive only the validated ID from mail. Never put message bodies, URLs or secrets into instructions. Special signing belongs at the serialized wire boundary.
5. Test the return path using `tests/harness.py`. Check that the first matching answer goes to its sender and that a duplicate, wrong parent or receipt never starts another task. Use mocked transports only.
6. Update the [compatibility table](docs/adapters.md) and include a non-working placeholder profile. Explain what you exercised on a real provider and what remains simulated.

## Review checklist

Keep changes focused. Explain data migrations and recovery before changing the journal. Make a separate proposal for changes to trust boundaries or the message format. Regenerate diagrams from their [sources](docs/diagrams/README.md) when the documented flow changes. Submit a pull request with synthetic reproduction steps. Contributions are provided under [MIT](LICENSE).
