# Relay

Read `README.md` first. Keep the gate small: a new rule needs a test showing what goes wrong without it.

- Nothing in `relay/` may name or assume a provider. Provider code belongs in an adapter.
- `relay/rules.py` stays free of input and output. Identity comes from the transport, never from text an agent wrote.
- Everything here is public. Use synthetic data only, and no names, paths or details from other projects.
- Run `python3 -m pytest -q tests` before proposing a change.
