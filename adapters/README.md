# Relay worker adapter

Runs one assignment with one provider's own CLI and writes a report.

    adapter.py --provider codex|claude|antigravity assignment.json workdir result.json

The files are described in [`docs/worker-contract.md`](../docs/worker-contract.md). This adapter also reads two optional
assignment fields, `resume` (a session id) and `timeout_s` (default 1800), and reports `head_commit` for an author.
No result file means the adapter itself died: treat the state as unknown.

**What it guarantees**
- The result is a report, not evidence. The launcher pushes, and the gate checks the commit itself.
- It refuses to start unless the CLI is signed in with a subscription. API keys, GitHub tokens and gate keys in the caller's
  environment are withheld from the agent.
- An author run completes only with a real change inside `paths`. A verdict counts only if it names the assigned commit and the
  reviewer left every file untouched.
- If the agent touched git's own settings, nothing is committed and no git command runs afterwards.

**Limits**
- It keeps secrets out of the agent's environment, not off its disk. Keep gate and GitHub keys on a different machine or user.
- Claude authors get file tools only, so they cannot run tests. The gate's checks do that.
- Linux and macOS process handling only. Native Windows needs a small change; WSL should work. Neither is tested.
- `--allow-api-key` exists for the tests. Do not use it for real work: it permits billed use.

**Tests:** `./run_tests.sh [filter]` runs the real CLIs against `fake_model.py`. No account is used and nothing is billed.
`python3 -m pytest -q test_pipeline.py` takes one task through the real gate for every author and reviewer pair.
Set `RELAY_CODEX_BIN`, `RELAY_CLAUDE_BIN` or `RELAY_AGY_BIN` if a CLI is not on PATH.
Tested with Codex 0.180.0, Claude Code 2.1.358 and agy 1.6.4 (agy with a fake API key, because its sign-in can't be imitated).
