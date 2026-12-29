"""List tasks that someone started and nobody finished, for whoever continues them."""

import json
import subprocess
from datetime import datetime, timezone


def timestamp(text):
    return datetime.fromisoformat(text)


def unfinished(tasks, events, branches, now):
    last = {e["name"]: timestamp(e["at"]) for e in events if e["folder"] == "tasks"}
    rows = []
    for name, task in tasks.items():
        if task["state"] in ("merged", "cancelled", "undone"):
            continue
        branch = f'relay/{name}/a{task["attempt"]}' if task["attempt"] else None
        pushed = branches.get(branch)
        latest = last[name]
        if pushed:
            latest = max(latest, timestamp(pushed["at"]))
        rows.append({
            "name": name,
            "state": task["state"],
            "holder": task["author"],
            "branch": branch,
            "pushed": pushed["commit"] if pushed else None,
            "idle": int((now - latest).total_seconds()),
            "paused": task["paused"],
        })
    return sorted(rows, key=lambda row: (-row["idle"], row["name"]))


def cell(value):
    if value is None:
        return "—"
    if isinstance(value, dict):
        value = json.dumps(value, ensure_ascii=False)
    return str(value).replace("|", r"\|")


def main():
    from relay.gate import Gate

    git_dir = subprocess.check_output(["git", "rev-parse", "--absolute-git-dir"], text=True).strip()
    gate = Gate("origin", git_dir)
    if gate.git("rev-parse", "--is-shallow-repository") == "true":
        raise SystemExit("Fetch full history with git fetch --unshallow first.")
    tip = gate.git("rev-parse", "--verify", "refs/remotes/origin/relay-ledger")
    prefix = "refs/remotes/origin/"
    refs = gate.git("for-each-ref", "--format=%(refname) %(objectname) %(committerdate:iso-strict)",
                    prefix + "relay/")
    branches = {}
    for line in refs.splitlines():
        ref, commit, at = line.split()
        branches[ref.removeprefix(prefix)] = {"commit": commit, "at": at}

    rows = unfinished(gate.all("tasks", tip), gate.history(tip), branches, datetime.now(timezone.utc))
    print("# Unfinished tasks\n")
    print("A long silence never means the holder gave the task up.\n")
    if not rows:
        print("No unfinished tasks.")
        return
    print("| Task | State | Holder | Branch | Pushed commit | Idle (seconds) | Paused |")
    print("| --- | --- | --- | --- | --- | ---: | --- |")
    for row in rows:
        print("| " + " | ".join(cell(value) for value in row.values()) + " |")


if __name__ == "__main__":
    main()
