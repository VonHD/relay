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

[`docs/setup.md`](docs/setup.md) has the steps. Only a person with admin access can do them. An agent with admin access could undo them, so agents must not have it.

## Tests

`python3 -m pytest -q tests` needs Python 3.11 or later, pytest and git on Linux.
