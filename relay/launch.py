"""Carries one task between workers of any provider until it is merged or needs a person.

A worker is a command: `adapter assignment.json workdir result.json` (docs/worker-contract.md).
This loop spends agent time, so it claims before starting one. It never treats a worker's
word as evidence: the gate checks the commit.
"""
import json
import subprocess
import tempfile
from pathlib import Path

from .rules import Refused

STATUSES = ("completed", "interrupted", "quota", "auth", "timeout", "failed")


class Stop(Exception):
    """The task needs a person, or time. Its claim stays where it is."""
    until = None


def git(d, *a):
    r = subprocess.run(["git", *a], cwd=d, capture_output=True, text=True)
    if r.returncode:
        raise Stop(f"git {a[0]} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def start(adapter, assignment, top, workdir, timeout):
    (top / "assignment.json").write_text(json.dumps(assignment, indent=1))
    result = top / "result.json"
    try:
        subprocess.run([*adapter, str(top / "assignment.json"), str(workdir), str(result)], timeout=timeout)
        r = json.loads(result.read_text())
        status = r["status"] if r["status"] in STATUSES else "failed"
    except subprocess.TimeoutExpired:
        r, status = {}, "timeout"
    except (OSError, ValueError, KeyError, TypeError):
        r, status = {}, "failed"
    if status != "completed":
        stop = Stop(f"{assignment['role']} stopped: {status}" + (f", retry after {r['resets_at']}" if r.get("resets_at") else ""))
        stop.until = r.get("resets_at")
        raise stop
    return r


def checkout(gate, top, commit, branch):
    d = top / "work"
    git(top, "clone", "-q", "--no-tags", gate.remote, str(d))
    if branch and git(d, "ls-remote", "origin", f"refs/heads/{branch}"):
        commit = f"origin/{branch}"                 # earlier work of this same attempt
    git(d, "checkout", "-q", "--detach", commit)
    git(d, "remote", "remove", "origin")            # a worker has nowhere to push
    return d


def author(gate, actor, adapter, a, timeout):
    with tempfile.TemporaryDirectory(prefix="relay-author-") as t:
        d = checkout(gate, Path(t), a["base"], a["branch"])
        start(adapter, a, Path(t), d, timeout)
        head = git(d, "rev-parse", "HEAD")
        git(d, "push", "-q", gate.remote, f"{head}:refs/heads/{a['branch']}")
    gate.do(actor, "submit", a["task"], run=a["run"], commit=head)


def reviewer(gate, actor, adapter, task, timeout):
    a = gate.review_assignment(task)
    with tempfile.TemporaryDirectory(prefix="relay-review-") as t:
        d = checkout(gate, Path(t), a["commit"], None)
        r = start(adapter, a, Path(t), d, timeout)
    if r.get("verdict") not in ("accept", "reject"):
        raise Stop("reviewer gave no verdict")
    gate.do(actor, "review", task, commit=r.get("commit"), revision=a["revision"], verdict=r["verdict"], findings=r.get("findings") or [])


def run(gate, task, author_as, review_as, adapters, resume=False, timeout=3600):
    """Returns (final task state, why it stopped). `resume` is explicit: held work may still be running."""
    try:
        t = gate.advance(task)
        a = None
        while True:
            if t["state"] == "open":
                a = gate.do(author_as, "claim", task)
            elif t["state"] in ("working", "failed"):
                if a is None and not resume:
                    raise Stop(f"already held by {t['author']}; resume it only if that run has ended")
                a = gate.do(author_as, "resume", task)
            if t["state"] in ("open", "working", "failed"):
                try:
                    author(gate, author_as, adapters[author_as], a, timeout)
                except Stop as e:       # say so in the ledger, so that whoever looks next knows
                    gate.do(author_as, "suspend", task, run=a["run"], why=str(e), until=e.until)
                    raise
            elif t["state"] == "checked":
                reviewer(gate, review_as, adapters[review_as], task, timeout)
            else:
                return t, {"merged": "done", "reviewed": "waiting for the owner's approval", "escalated": "corrections used up"}.get(t["state"], t["state"])
            t = gate.advance(task)
    except (Stop, Refused) as e:
        return gate.task(task), str(e)
