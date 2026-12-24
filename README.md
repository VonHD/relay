# Relay

A small gate for work done by AI agents from different providers. It decides what counts as done and what may be merged. It does not contain an agent, a chat interface or a scheduler, and it has no idea which provider wrote a change.

**Status: prototype.** The rules are tested on local git. They are not yet enforced on this repository: that needs the setup below.

## What it enforces

- One worker holds a task at a time. Silence never ends a claim; an authorized takeover does.
- The gate runs the checks itself, on the exact commit, with tests the author cannot weaken.
- Corrections are limited. After the limit, only the owner can reopen a task.
- A reviewer from another provider must accept that commit. The owner must also approve it where the task or the path needs it.
- Only the gate changes `main` and the ledger.

It does not make tests unforgeable: hostile code under test can fake a report. That is why review is required as well.

## Parts

| File | Role |
| --- | --- |
| `relay/rules.py` | Every rule, as one function with no input or output |
| `relay/gate.py` | Ledger, checks and merging, using only git |
| `relay/github.py` | Requests and answers as issue comments |
| `relay/launch.py` | Carries a task between workers until it is merged or needs a person |
| `relay/policy.json` | Who may do what. Read from `main`, and never changeable by a task |
| `docs/worker-contract.md` | How to connect a provider |

The ledger is the branch `relay-ledger`: one file per task and one commit per event.

## Setup on GitHub

1. Create an environment `relay-gate`, limited to the `main` branch, holding a write deploy key as `RELAY_DEPLOY_KEY`. The limit matters: without it, a workflow pushed to any branch could use the key.
2. Add a ruleset for `main` and `relay-ledger` that blocks creation, updates, deletion and force pushes, with deploy keys as the only bypass.
3. Agents must not have admin access, because an admin can remove the ruleset.

## Tests

`python3 -m pytest -q tests` needs Python 3.11 or later, pytest and git on Linux.
