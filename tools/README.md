# Tools

Helpers around Relay. Agents may change this folder through a task. Nothing here is used by the gate or has any rights.

## Task report

From the repository root in a full clone, run

```sh
git fetch origin refs/heads/relay-ledger:refs/remotes/origin/relay-ledger
python3 -m tools.report > task-report.md
```

The report reads the fetched ledger locally. It lists all tasks, then shows
each action in ledger order with the actor, UTC timestamp, time since the previous action on that task, attempt and resulting
state. A takeover keeps earlier attempts in the same timeline. Elapsed time
includes pauses and waiting for review or approval. It runs from opening to
merge, cancellation or the time you generate the report.

Each recorded action after opening by an exact human owner identity in the
checked-out policy counts once. Approvals count. Agent actions on the owner's
behalf, rejected requests that never reached the ledger, notes and conversations
outside Relay don't count. A zero means no direct owner actions were recorded.
