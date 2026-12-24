# Worker contract

A worker is any command that accepts:

    adapter assignment.json workdir result.json

The launcher claims the task first, then runs the adapter in a fresh checkout with no remote. The agent needs no GitHub credential.

## assignment.json

| Field | Meaning |
| --- | --- |
| `role` | `author` or `reviewer` |
| `task`, `attempt`, `branch` | Names. The launcher does the pushing |
| `revision` | How many times the scope has changed. The launcher returns it with a review |
| `spec`, `paths` | What to do, and the only paths that may change |
| `previous` | For an author: evidence from the last failed check or review, or null |
| `corrections_left` | For an author |
| `commit`, `evidence` | For a reviewer: the exact commit, already checked out, and the gate's check result |

## result.json

| Field | Meaning |
| --- | --- |
| `status` | `completed`, `interrupted`, `quota`, `auth`, `timeout` or `failed` |
| `resets_at` | When quota returns, or null |
| `commit`, `verdict`, `findings` | For a reviewer. `verdict` is `accept`, `reject` or null |
| `provider`, `session_id`, `usage`, `summary` | For information only |

An author commits its work in `workdir`. Nothing in the result is evidence: `completed` only means the gate should look. Every other status stops the launcher and leaves the claim in place. A reviewer that gives no verdict has not approved anything.
