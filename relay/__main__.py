"""python3 -m relay --remote URL --actor NAME OPERATION [TASK] ['{"json": "arguments"}']

--actor is trusted. Only a transport that has authenticated the caller may set it.
"""
import argparse
import json
import sys
from pathlib import Path

from .gate import Gate
from .github import pull_text
from .rules import Refused

p = argparse.ArgumentParser(prog="relay", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("--remote", required=True)
p.add_argument("--dir", default=str(Path.home() / ".cache/relay-gate"))
p.add_argument("--actor", default="")
p.add_argument("op", help="open claim resume suspend revise submit review approve takeover cancel note confirm settle delegate revoke undo undo-all adopt | catchup advance status history review-assignment pull-text")
p.add_argument("task", nargs="?")
p.add_argument("args", nargs="?", default="{}")
a = p.parse_args()
Path(a.dir).parent.mkdir(parents=True, exist_ok=True)
gate = Gate(a.remote, a.dir)
try:
    if a.op == "history":
        out = gate.history()
    elif a.op == "catchup":
        print(gate.catchup(a.actor))
        sys.exit()
    elif a.op == "status":
        out = gate.task(a.task) if a.task else {k: {x: v[x] for x in ("state", "attempt", "author", "corrections", "commit")} for k, v in gate.tasks().items()}
    elif a.op == "advance":
        out = gate.advance(a.task)
    elif a.op == "pull-text":
        print("\n\n".join(pull_text(a.task, gate.task(a.task))))
        sys.exit()
    elif a.op == "review-assignment":
        out = gate.review_assignment(a.task)
    else:
        out = gate.do(a.actor, a.op, a.task, **json.loads(a.args))
        if a.op == "undo-all":
            out = gate.undo_all(a.actor, a.task)
except Refused as e:
    sys.exit(f"REFUSED: {e}")
print(json.dumps(out, indent=1))
