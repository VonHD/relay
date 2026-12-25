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

## Shared state

No assistant's own memory is the record. After every event the gate rewrites `STATE.md` on the branch `relay-ledger`: what waits on the owner, who holds which task, open questions, decisions, verified results and recent events. Any assistant that can read a file on GitHub can pick up from there. `python3 -m relay --remote URL --actor NAME catchup` adds what that account missed.

- Changing the assistant you talk to moves no task. Only claim, resume and an authorized takeover do.
- Changing a task's scope keeps its name and holder, and voids earlier checks, reviews and approvals. Only the owner can let it touch more files.
- The same request delivered twice acts once. Rerunning an old request is refused once its task has changed, so an old approval cannot be replayed.
- A worker that hits its usage limit suspends its task and still holds it.
- A decision written by an agent stays "not confirmed" until the owner confirms those exact words.

This repository is public and its history is permanent, so the policy accepts only notes named `demo-…`, which must hold synthetic text.

## Parts

| File | Role |
| --- | --- |
| `relay/rules.py` | Every rule, as one function with no input or output |
| `relay/gate.py` | Ledger, checks and merging, using only git |
| `relay/github.py` | Requests and answers as issue comments |
| `relay/state.py` | The shared state page and the catch-up summary |
| `relay/launch.py` | Carries a task between workers until it is merged or needs a person |
| `relay/policy.json` | Who may do what. Read from `main`, and never changeable by a task |
| `docs/worker-contract.md` | How to connect a provider |

The ledger is the branch `relay-ledger`: one file per task and one commit per event.

## Setup on GitHub

[`docs/setup.md`](docs/setup.md) has the steps. Only a person with admin access can do them. An agent with admin access could undo them, so agents must not have it.

## Tests

`python3 -m pytest -q tests` needs Python 3.11 or later, pytest and git on Linux.
