"""GitHub as the transport: requests arrive as issue comments, answers go back as comments.

GitHub authenticates the commenter, so identity comes from the event and never from the text:
`login` for a person or bot, `login via app` when a GitHub App acted for that login.

    /relay approve TASK 1a2b3c4          a person, from a phone
    /relay confirm NOTE 1a2b3c4          the same, for the exact words of a decision
    /relay claim TASK                    a launcher
    /relay review TASK
    {"commit": "...", "verdict": "accept", "findings": []}
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

from .gate import NOTE_OPS, Gate
from .rules import Refused, Repeated, need, note_id

COMMAND = re.compile(r"/relay ([a-z-]+) ([A-Za-z0-9-]+)(?: ([0-9a-f]{7,40}))?")
MARK = "<!-- relay-reply:{} -->"
GATE_BOT = "github-actions[bot]"


def identity(comment):
    app = comment.get("performed_via_github_app")
    return comment["user"]["login"] + (f" via {app['slug']}" if app else "")


def parse(body):
    """(operation, task, arguments, commit prefix), or None if the comment is not a request."""
    first, _, rest = body.replace("\r", "").partition("\n")
    m = COMMAND.fullmatch(first.strip())
    if not m:
        return None
    rest = re.sub(r"^```(?:json)?\n|\n```$", "", rest.split("\n---\n")[0].strip())
    try:
        args = json.loads(rest) if rest else {}
        need(isinstance(args, dict), "arguments must be a JSON object")
    except ValueError:
        raise Refused("arguments are not valid JSON") from None
    return m[1], m[2], args, m[3]


def handle(gate, comment, rerun=False):
    """Carry out one comment. Returns the answer, or None if the comment is not a request.

    Anyone who can rerun a workflow can repeat an old comment with its author's authority, so a rerun counts
    only if its task has not changed since. A first delivery always counts: others may overtake it on the way."""
    try:
        request = parse(comment["body"])
        if request is None:
            return None
        op, task, args, commit = request
        for k in ("request", "written"):    # these come from GitHub, never from the text
            args.pop(k, None)
        if op in NOTE_OPS:
            if commit:
                current = gate.notes().get(task)
                need(current and note_id(current).startswith(commit), "the text has changed; read it again")
                args["commit"] = note_id(current)
            gate.do(identity(comment), op, task, request=str(comment["id"]), written=comment["created_at"] if rerun else None, **args)
            return {"ok": True, "result": {}, "state": "recorded", "commit": None, "evidence": None}
        if op == "advance":
            need(identity(comment) in gate.policy()["actors"], "unknown account")
            out = {}
        else:
            if commit:
                current = gate.task(task)["commit"] or ""
                need(current.startswith(commit), "that is not the commit this task is waiting on")
                args["commit"] = current
            try:
                out = gate.do(identity(comment), op, task, request=str(comment["id"]), written=comment["created_at"] if rerun else None, **args)
            except Repeated:        # delivered again: finish and answer, but do not do it again
                out = gate.repeated(identity(comment), op, task, str(comment["id"]))
        state = gate.advance(task)
        return {"ok": True, "result": out if op in ("claim", "resume") else {}, "state": state["state"], "commit": state["commit"], "evidence": state["evidence"]}
    except Refused as e:
        return {"ok": False, "refused": str(e)}


def api(method, path, body=None, token=None):
    base = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    q = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None, method=method,
                               headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "relay-gate"})
    with urllib.request.urlopen(q, timeout=30) as r:
        return json.load(r)


def reply_text(comment_id, answer):
    if not answer["ok"]:
        head = f"Refused: {answer['refused']}"
    else:
        head = f"State: **{answer['state']}**" + (f" at `{answer['commit'][:7]}`" if answer["commit"] else "")
    data = json.dumps(answer, indent=1).replace("```", "'''")
    return f"{MARK.format(comment_id)}\n{head}\n\n<details><summary>Details</summary>\n\n```json\n{data}\n```\n\n</details>"


def main():
    """Entry point of the workflow."""
    with open(sys.argv[1]) as f:
        event = json.load(f)
    comment = event["comment"]
    token = os.environ.pop("GITHUB_TOKEN")
    answer = handle(Gate(os.environ["RELAY_REMOTE"], os.environ["RELAY_DIR"]), comment, rerun=os.environ.get("RELAY_ATTEMPT") != "1")    # unknown counts as a rerun
    if answer:
        api("POST", f"/repos/{event['repository']['full_name']}/issues/{event['issue']['number']}/comments", {"body": reply_text(comment["id"], answer)}, token)


class RemoteGate(Gate):
    """The same operations for a launcher that may not touch the ledger: it asks by comment, and reads the public ledger."""

    def __init__(self, remote, workdir, comments, wait=900):
        super().__init__(remote, workdir)
        self.comments, self.wait = comments, wait       # comments: object with post(body) -> id and list() -> [comment]

    def do(self, actor, op, task, **args):
        """`actor` is ignored: GitHub decides who we are."""
        n = self.comments.post(f"/relay {op} {task}\n```json\n{json.dumps(args)}\n```")
        until = time.time() + self.wait
        while time.time() < until:
            for c in self.comments.list():
                if c["user"]["login"] == GATE_BOT and c["body"].startswith(MARK.format(n)):
                    answer = json.loads(c["body"].split("```json\n")[1].split("\n```")[0])
                    need(answer["ok"], answer.get("refused"))
                    return answer["result"]
            time.sleep(5)
        raise Refused("the gate did not answer in time; read the ledger before asking again")

    def record(self, *a, **k):
        raise Refused("only the gate writes the ledger")

    def advance(self, task):
        """The gate advances by itself after every request, so there is only waiting to do."""
        until = time.time() + self.wait
        t = self.task(task)
        while t["state"] in ("checking", "merging") and time.time() < until:
            time.sleep(5)
            t = self.task(task)
        return t


if __name__ == "__main__":
    main()
