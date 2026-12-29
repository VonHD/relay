"""Print a Markdown report from the fetched Relay ledger."""

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path


def timestamp(event):
    return datetime.fromisoformat(event["at"]).astimezone(timezone.utc)


def intervened(event, owners):
    return event["actor"] in owners and event["op"] != "open"


def report(events, owners, now):
    """Group the gate's chronological history without resetting on handoff."""
    tasks = {}
    for event in events:
        if event["folder"] == "tasks":
            tasks.setdefault(event["name"], []).append(event)

    rows = []
    for name, history in tasks.items():
        if history[0]["op"] != "open":
            raise ValueError(f"Incomplete history for {name}. Fetch the full ledger.")
        last = history[-1]
        finished = last["state"] in ("merged", "cancelled", "undone")
        end = timestamp(last) if finished else now
        rows.append({
            "name": name,
            "state": last["state"],
            "seconds": int((end - timestamp(history[0])).total_seconds()),
            "interventions": sum(intervened(e, owners) for e in history),
            "events": history,
        })
    return rows


def markdown(rows, owners, now):
    yield "# Relay task report"
    yield ""
    yield f"Snapshot {now:%Y-%m-%d %H:%M:%S UTC}. Elapsed time includes pauses and waits."
    yield "The clock stops at merge or cancellation. Other tasks run through the snapshot."
    yield ""
    yield "Owner actions count direct human actions recorded after opening, including approvals."
    yield "Agent actions, chats and refused requests are excluded."
    yield ""
    if not rows:
        yield "No tasks recorded."
        return
    yield "| Task | State | Elapsed | Owner actions |"
    yield "| --- | --- | ---: | ---: |"
    for row in rows:
        duration = timedelta(seconds=row["seconds"])
        yield f'| `{row["name"]}` | {row["state"]} | {duration} | {row["interventions"]} |'

    for row in rows:
        yield ""
        yield f'## {row["name"]}'
        yield ""
        yield "| UTC | Since previous | Attempt | Actor | Action | Result |"
        yield "| --- | ---: | ---: | --- | --- | --- |"
        previous = None
        for event in row["events"]:
            at = timestamp(event)
            gap = at - previous if previous else "—"
            previous = at
            actor = event["actor"]
            if intervened(event, owners):
                actor = f"**{actor} (owner)**"
            yield (f'| {at:%Y-%m-%d %H:%M:%S} | {gap} | {event["attempt"]} | '
                   f'{actor} | {event["op"]} | {event["state"]} |')


def main():
    from relay.gate import Gate

    git_dir = subprocess.check_output(["git", "rev-parse", "--absolute-git-dir"], text=True).strip()
    gate = Gate("origin", git_dir)
    if gate.git("rev-parse", "--is-shallow-repository") == "true":
        raise SystemExit("Fetch full history with git fetch --unshallow first.")
    events = gate.history("refs/remotes/origin/relay-ledger")
    policy = json.loads(Path("relay/policy.json").read_text())
    owners = {actor for actor, info in policy["actors"].items()
              if info["provider"] == "human" and "owner" in info["roles"]}
    now = datetime.now(timezone.utc)
    print("\n".join(markdown(report(events, owners, now), owners, now)))


if __name__ == "__main__":
    main()
