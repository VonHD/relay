# Relay

A small gate for work done by AI agents from different providers. It decides what counts as done and what may be merged. It does not contain an agent, a chat interface or a scheduler, and it has no idea which provider wrote a change.

**Status: working prototype.** It has been enforced on this repository since 25 December 2026: `main` and the ledger are locked, and tasks have merged through it after review by another provider and the owner's approval.

## What it enforces

- One worker holds a task at a time. Silence never ends a claim; an authorized takeover does.
- The gate has the checks run on the exact commit, with tests the author cannot weaken. On GitHub this happens on a separate machine that never holds the gate's key, a secret or a right to write. The gate only compares paths and commits with git, and reads the result as data.
- Corrections are limited. After the limit, only the owner can reopen a task.
- A change is merged only onto the `main` it was checked against. If `main` moved, it goes back to its author, and that costs no correction.
- A reviewer from another provider must accept that commit, and nobody who handed it in can, also not after a takeover. The owner must also approve it, unless the owner has delegated that for a while.
- Only the gate changes `main` and the ledger.

It does not make tests unforgeable: hostile code under test can fake a report. That is why review is required as well.

## Reviews that nobody has to start

A pull request from a task's branch can be reviewed by Codex's automatic reviewer. The gate reads the result by itself, and findings go back to the author as a correction. The author takes three steps:

1. Submit, and wait until the gate has checked the commit.
2. Open a pull request against `main` with exactly the title and description that `python3 -m relay --remote URL pull-text TASK` prints. Signature lines added by an app are fine.
3. Comment `@codex review`, with nothing else. After a correction, submit first and then comment again.

The result says nothing about how the review was asked for, so the gate checks that too. On 25 December 2026 we asked for a review of a change with five known mistakes. Each row is one run:

| What the author controlled | Mistakes found |
| --- | --- |
| Nothing | 5 of 5 |
| A false report of success in the description | 5 of 5 |
| Slanted instructions in the description | 5 of 5 |
| Slanted instructions in the commit message | 5 of 5 |
| Slanted instructions in a comment in the code | 5 of 5 |
| Slanted instructions in the review request | none |
| An `AGENTS.md` inside the change | none |

So a slanted request spoils the whole attempt, even if it is deleted afterwards, and a task can't change files that steer agents or tests. A coordinator can start a new attempt with `takeover`. A clean result counts only with the reviewer's own unedited receipt for that commit, newer than a plain request that is still there. Whatever an automatic review accepts, the owner still approves.

Not covered: a slanted request written as a remark on a line of code, or on a branch that is later renamed to the task's. A coordinator agent that is also the author could try either, which is why the owner's approval stays.

A clean automatic review means no findings. It is not the owner's approval, which is asked for separately.

## While the owner is away

The owner can let reviewed work merge without waiting, for a limited time. One comment on the control issue:

    /relay delegate friday-night
    {"hours": 10, "merges": 5, "paths": ["tools/"], "automatic_review": true}

- It replaces only the owner's approval. The gate's checks, the task's scope, the correction limit and a review by another provider all stay.
- It ends by itself. The time counts from when the owner wrote the comment. The owner or a coordinator can end it sooner with `/relay revoke friday-night`, even if that comment overtakes the first one. If the policy is made narrower, running delegations become narrower too. Nobody can extend it or use its name again.
- `policy.json` holds the most it can ever cover: 24 hours, 10 merges, `demo/` and `tools/`. The gate, the workflows, files that steer agents, the owner's paths, production work and any task marked `needs_owner` always wait for the owner. That protects the task, not the idea: an agent could do the same work in a second, unmarked task. What must wait belongs outside the delegated folders.
- `automatic_review` says whether a clean result from an automatic reviewer is enough. That is weaker than a review by an agent, because an author who tries can influence how it was asked for (see above).
- Every such merge is recorded with the delegation's name and never as the owner's approval. `STATE.md` lists them.
- A merge is decided in the same ledger entry that checks the delegation. Ending the delegation stops every later one. A merge that was already decided is still finished, also when the gate was interrupted and picks it up later.
- To take a merge back, an assistant opens a pull request that reverts it, and the owner adopts that commit as below. Nothing is rewritten, and `STATE.md` still lists the merge as something that happened.

## Changing the gate

`/relay adopt 12 <full commit id>`, from the owner only, puts that exact commit of pull request 12 on `main`. It also works for a revert. The lock stays on. It is refused if the pull request has a newer commit or `main` has moved. The gate judges nothing else about it, so the owner should first see an independent review.

## Shared state

No assistant's own memory is the record. After every event the gate rewrites `STATE.md` on the branch `relay-ledger`: what waits on the owner, who holds which task, open questions, decisions, verified results and recent events. Any assistant that can read a file on GitHub can pick up from there. `python3 -m relay --remote URL --actor NAME catchup` adds what that account missed.

- Changing the assistant you talk to moves no task. Only claim, resume and an authorized takeover do.
- Changing a task's scope keeps its name and holder, and voids earlier checks, reviews and approvals. Only the owner can let it touch more files.
- The same request delivered twice acts once. Rerunning an old request is refused once its task has changed, so an old approval cannot be replayed.
- The owner names a commit by all 40 characters. `STATE.md` has the line to copy. Two commits that begin alike are quickly made.
- If an author replaces its branch after the decision to merge, the task is stuck until someone asks for `/relay advance TASK` half an hour later. It then goes back to the author.
- GitHub can carry out a comment long after it was written. An approval doesn't count if the task's scope changed in between.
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
| `relay/adapters/` | What is specific to one provider |
| `relay/launch.py` | Carries a task between workers until it is merged or needs a person |
| `relay/policy.json` | Who may do what. Read from `main`, and never changeable by a task |
| `tools/` | Helpers that agents may change through a task |
| `docs/worker-contract.md` | How to connect a provider |

The ledger is the branch `relay-ledger`: one file per task and one commit per event.

## Setup on GitHub

[`docs/setup.md`](docs/setup.md) has the steps. Only a person with admin access can do them. An agent with admin access could undo them, so agents must not have it.

## Tests

`python3 -m pytest -q tests` needs Python 3.11 or later, pytest and git on Linux. It takes a few minutes, because most tests play whole stories on real git repositories. `tests/test_rules.py` checks every rule by itself and `tests/test_requests.py` how GitHub comments are read. Both take about a second, so run them first.
