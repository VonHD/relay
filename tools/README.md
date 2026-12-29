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

## Unfinished tasks

From the root of a full clone, refresh the ledger and attempt branches, then
print the read-only Markdown overview.

```sh
git fetch --prune origin '+refs/heads/relay-ledger:refs/remotes/origin/relay-ledger' '+refs/heads/relay/*:refs/remotes/origin/relay/*'
python3 -m tools.unfinished
```

**Waiting on the owner** lists escalations and tasks that still need owner
approval for the reviewed commit. The **Next** column shows who acts next
and what to do. A paused holder must resume before submitting.

The longest idle tasks come first, with ties sorted by name. The page rounds
down to days and hours, hours and minutes, or minutes. Idle seconds
run from the later of the last task event and the fetched branch tip's
committer time. Git does not record the actual push time in a clone.
After takeover, the previous attempt's branch stays visible until the next
claim. Check the holder and pause details before continuing. Silence never
releases a claim.

## Who tasks wait for

From the root of a full clone, refresh the ledger, then print a read-only
Markdown table.

```sh
git fetch origin refs/heads/relay-ledger:refs/remotes/origin/relay-ledger
python3 -m tools.waits
```

Each task's time is split by who had to act: nobody (not claimed yet), the
worker, the gate, a reviewer or the owner. Unfinished tasks run until now.
The last row adds up all tasks. Corrections are failed checks and rejected
reviews. Handoffs are takeovers.

The time for `owner` includes the time before the owner has seen the request,
so it measures waiting, not effort. The time for `worker` includes pauses.
