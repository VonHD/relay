"""List tasks that someone started and nobody finished, for whoever continues them."""

from datetime import datetime


def timestamp(text):
    return datetime.fromisoformat(text)


def unfinished(tasks, events, branches, now):
    last = {e["name"]: timestamp(e["at"]) for e in events if e["folder"] == "tasks"}
    rows = []
    for name, task in tasks.items():
        if task["state"] in ("merged", "cancelled"):
            continue
        branch = f'relay/{name}/a{task["attempt"]}' if task["attempt"] else None
        pushed = branches.get(branch)
        rows.append({
            "name": name,
            "state": task["state"],
            "holder": task["author"],
            "branch": branch,
            "pushed": pushed["commit"] if pushed else None,
            "idle": int((now - last[name]).total_seconds()),
            "paused": task["paused"],
        })
    return rows
