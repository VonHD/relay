"""Print who each Relay task was waiting for, from the fetched ledger."""

import subprocess
from datetime import datetime, timedelta, timezone

TURN = {"open": "nobody", "working": "worker", "failed": "worker", "checking": "gate", "merging": "gate",
        "checked": "reviewer", "reviewed": "owner", "escalated": "owner"}
FINISHED = ("merged", "cancelled")
PARTIES = ("nobody", "worker", "gate", "reviewer", "owner")


def waits(events, now):
    tasks = {}
    for event in events:
        if event["folder"] == "tasks":
            tasks.setdefault(event["name"], []).append(event)

    rows = []
    for name, history in tasks.items():
        times = [datetime.fromisoformat(event["at"]) for event in history]
        spent = dict.fromkeys(PARTIES, timedelta())
        for event, start, end in zip(history, times, [*times[1:], now]):
            if event["state"] in FINISHED:
                continue
            if event["state"] not in TURN:
                raise ValueError(f"unknown state {event['state']!r} in {name}")
            spent[TURN[event["state"]]] += end - start
        rows.append({
            "name": name,
            "state": history[-1]["state"],
            "seconds": {party: int(time.total_seconds()) for party, time in spent.items()},
            "corrections": sum(e["op"] in ("checked", "review") and e["state"] in ("failed", "escalated") for e in history),
            "handoffs": sum(e["op"] == "takeover" for e in history),
        })
    return rows


def markdown(rows):
    def line(name, state, seconds, corrections, handoffs):
        cells = [name, state, *(str(timedelta(seconds=seconds[party])) for party in PARTIES), corrections, handoffs]
        return "| " + " | ".join(map(str, cells)) + " |"

    total = {party: sum(row["seconds"][party] for row in rows) for party in PARTIES}
    return "\n".join([
        "| Task | State | Nobody | Worker | Gate | Reviewer | Owner | Corrections | Handoffs |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        *(line(f"`{row['name']}`", row["state"], row["seconds"], row["corrections"], row["handoffs"]) for row in rows),
        line("Total", "", total, sum(row["corrections"] for row in rows), sum(row["handoffs"] for row in rows)),
    ])


def main():
    from relay.gate import Gate

    git_dir = subprocess.check_output(["git", "rev-parse", "--absolute-git-dir"], text=True).strip()
    gate = Gate("origin", git_dir)
    if gate.git("rev-parse", "--is-shallow-repository") == "true":
        raise SystemExit("Fetch full history with git fetch --unshallow first.")
    print(markdown(waits(gate.history("refs/remotes/origin/relay-ledger"), datetime.now(timezone.utc))))


if __name__ == "__main__":
    main()
