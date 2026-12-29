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


def next_step(task):
    state = task["state"]
    if state == "open":
        return {"who": "anyone", "do": "claim it"}
    if state in ("working", "failed"):
        if task.get("paused") is not None:
            return {"who": "holder", "do": "resume it"}
        if state == "failed":
            return {"who": "holder", "do": "correct it and submit again"}
        return {"who": "holder", "do": "finish and submit it"}
    if state == "checked":
        return {"who": "reviewer", "do": "review it"}
    if state == "escalated":
        return {"who": "owner", "do": "reopen it with a new plan, or cancel it"}
    if state == "reviewed":
        approval = task.get("approved")
        if task["needs_owner"] and (not approval or approval["commit"] != task["commit"]):
            return {"who": "owner", "do": "approve it"}
    elif state not in ("checking", "merging"):
        raise ValueError(f"Unexpected task state {state!r}")
    return {"who": "gate", "do": "wait for it"}


def duration(seconds):
    if seconds < 60:
        return "less than 1 min"
    hours, minutes = divmod(seconds // 60, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days} d" + (f" {hours} h" if hours else "")
    if hours:
        return f"{hours} h" + (f" {minutes} min" if minutes else "")
    return f"{minutes} min"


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

    tasks = gate.all("tasks", tip)
    rows = unfinished(tasks, gate.history(tip), branches, datetime.now(timezone.utc))
    print_page(rows, tasks)


def print_page(rows, tasks):
    steps = {row["name"]: next_step(tasks[row["name"]]) for row in rows}
    print("# Unfinished tasks\n")
    print("## Waiting on the owner\n")
    actions = [f"- `{name}` — {step['do']}" for name, step in steps.items() if step["who"] == "owner"]
    print("\n".join(actions) or "Nothing.")
    print("\n## All unfinished tasks\n")
    print("A long silence never means the holder gave the task up.\n")
    if not rows:
        print("No unfinished tasks.")
        return
    print("| Task | State | Next | Holder | Branch | Pushed commit | Idle | Paused |")
    print("| --- | --- | --- | --- | --- | --- | ---: | --- |")
    for row in rows:
        step = steps[row["name"]]
        action = f"{step['who']}: {step['do']}"
        cells = (row["name"], row["state"], action, row["holder"], row["branch"],
                 row["pushed"], duration(row["idle"]), row["paused"])
        print("| " + " | ".join(map(cell, cells)) + " |")


if __name__ == "__main__":
    main()
