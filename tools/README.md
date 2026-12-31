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

## Ready to adopt

Before asking the owner to post `/relay adopt`, look whether the pull request's latest commit has what it needs. This reads GitHub through the `gh` command and changes nothing. Run it from `main`, never from the pull request's own branch.

```sh
python3 -m tools.ready OWNER/REPOSITORY NUMBER
```

It names what is missing: passing tests on GitHub, an up-to-date branch, and a clean review by Codex of that exact commit after a plain request. If nothing is missing, it prints the line for the owner to copy.

It exits with 0 if nothing is missing, 1 if something is, and 2 if it could not read the pull request.

What it can't tell:

- Whether the tests are any good. They come from the change itself.
- Whether a review request was deleted.
- Who wrote each commit. It only knows which app opened the pull request. If Codex wrote part of it, another provider must review that part.
- Whether another text in the change, such as a README, steered the reviewer.
- What a service reports as a commit status instead of a check.

It knows only Codex as a reviewer. A clean page is no approval, and the gate doesn't use it.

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
