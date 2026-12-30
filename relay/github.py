"""GitHub as the transport: requests arrive as issue comments, answers go back as comments.

GitHub authenticates the commenter, so identity comes from the event and never from the text:
`login` for a person or bot, `login via app` when a GitHub App acted for that login.

    /relay approve TASK 1a2b3c4          a person, from a phone
    /relay confirm NOTE 1a2b3c4          the same, for the exact words of a decision
    /relay delegate NAME                 the owner, followed by the terms as JSON
    /relay adopt 12 <full commit id>     the owner, for a pull request that changes the gate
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

from .adapters import codex_review as automatic
from .adapters import signatures
from .gate import DELEGATION_OPS, LEDGER, NOTE_OPS, Gate, order
from .rules import FINISHED, Refused, Repeated, moment, need, note_id

COMMAND = re.compile(r"/relay ([a-z-]+) ([A-Za-z0-9-]+)(?: ([0-9a-f]{7,40}))?")
MARK = "<!-- relay-reply:{} -->"
GATE_BOT = "github-actions[bot]"
BRANCH = re.compile(r"relay/([A-Za-z0-9-]+)/a([0-9]+)")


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
        need(not gate.policy()["actors"].get(identity(comment), {}).get("automatic"), "an automatic reviewer gives no commands")
        for k in ("request", "written", "at", "now"):    # these come from GitHub, never from the text
            args.pop(k, None)
        if op in NOTE_OPS:
            if commit:
                current = gate.notes().get(task)
                need(current and note_id(current).startswith(commit), "the text has changed; read it again")
                args["commit"] = note_id(current)
            gate.do(identity(comment), op, task, request=str(comment["id"]), written=comment["created_at"] if rerun else None, **args)
            return {"ok": True, "result": {}, "state": "recorded", "commit": None, "evidence": None}
        who, sent = identity(comment), {"request": str(comment["id"]), "written": comment["created_at"] if rerun else None}
        if op in DELEGATION_OPS:
            if op == "delegate":
                args["at"] = comment["created_at"]
            try:
                d = gate.do(who, op, task, **sent, **args)
            except Repeated:
                d = gate.all("delegations", gate.fetch(LEDGER))[task]
            result = {k: d[k] for k in ("paths", "merges", "automatic_review", "until")}
            return {"ok": True, "result": result, "state": "ended" if d["ended"] else f"delegated until {d['until'][:16].replace('T', ' ')} UTC", "commit": None, "evidence": None}
        if op == "adopt":
            c = gate.do(who, op, task, **sent, commit=commit)
            return {"ok": True, "result": {}, "state": "on main", "commit": c["commit"], "evidence": None}
        if op == "advance":
            need(identity(comment) in gate.policy()["actors"], "unknown account")
            out = {}
        else:
            if commit:
                current = gate.task(task)["commit"] or ""
                need(current.startswith(commit), "that is not the commit this task is waiting on")
                args["commit"] = current
            if op == "approve":
                # It names a commit, not a scope. The same commit can be accepted for a new scope while the approval waits in GitHub's queue.
                sent = moment(comment["created_at"]), int(comment["id"])
                need(not any((moment(e["at"]), order(e.get("request"))) > sent for e in gate.history() if (e["folder"], e["name"], e["op"]) == ("tasks", task, "revise")),
                     f"what {task} asks for changed after this was written; read it again and approve again")
            try:
                out = gate.do(identity(comment), op, task, request=str(comment["id"]), written=comment["created_at"] if rerun else None, **args)
            except Repeated:        # delivered again: finish and answer, but do not do it again
                out = gate.repeated(identity(comment), op, task, str(comment["id"]))
        state = gate.advance(task)
        return {"ok": True, "result": out if op in ("claim", "resume") else {}, "state": state["state"], "commit": state["commit"], "evidence": state["evidence"]}
    except Refused as e:
        return {"ok": False, "refused": str(e)}


def pull_text(task, t):
    """The only title and description a task's pull request may have, so that the author can't brief the reviewer."""
    return f"Relay task {task}", f"Review this change against the task below. It is the whole specification.\n\n{t['spec']}"


def slant(task, t, pull, requests):
    """What the author did that could tilt an automatic review, or None."""
    title, body = pull_text(task, t)
    if pull["base"]["ref"] != "main":
        return "the pull request is not against main, so the reviewer sees a different change"
    if pull["title"] != title or signatures.pull(pull["body"]) != signatures.tidy(body):
        return "the pull request's title or description is not the task's own text"
    if any(signatures.comment(r) != automatic.REQUEST for r in requests):
        return "a review request on this pull request says more than the plain request"
    return None


def pages(get, path):
    out, n = [], 1
    while True:
        page = get(f"{path}?per_page=100&page={n}")
        out += page
        if len(page) < 100:
            return out
        n += 1


def requests(talk):
    """What anyone's comments asked the reviewer to do. A mention that asks for no review starts none."""
    return [c["body"] for c in talk if automatic.asks(c["body"]) and "review" in c["body"].lower() and not c["user"]["login"].endswith("[bot]")]


def doubt(task, t, pull, issue, talk, get):
    """Why a result without findings is not good evidence, or None. Nothing here is taken on trust from the
    author: the receipt must be the reviewer's own, unedited, about this commit, and newer than a plain request."""
    asked = t.get("asked") or {}
    if asked.get("commit") != t["commit"]:
        return "no plain review request was recorded for this commit"
    request = [c for c in talk if c["id"] == asked["id"]]
    if not request or request[0]["updated_at"] != request[0]["created_at"]:
        return "the review request was edited or deleted"
    if not any(c["user"]["login"] == automatic.LOGIN and c["updated_at"] == c["created_at"] > asked["at"] and automatic.clean(c["body"], t["commit"]) for c in talk):
        return "there is no receipt from the reviewer for this commit after the request"
    if any(e["event"] == "base_ref_changed" for e in pages(get, f"{issue}/events")):
        return "the pull request was pointed at another branch at some time"
    return slant(task, t, pull, requests(talk))


def handle_pull(gate, event, get, rerun=False):
    """A comment on a pull request: a request for an automatic review, or that reviewer's result.

    Who acted is taken from `sender`. Anyone with write access can edit a bot's comment, but then they are the
    sender. Returns the answer, or None if there is nothing to say."""
    comment, sender, repo, number = event["comment"], event["sender"]["login"], event["repository"]["full_name"], event["issue"]["number"]
    issue, pull = f"/repos/{repo}/issues/{number}", get(f"/repos/{repo}/pulls/{number}")
    m = BRANCH.fullmatch(pull["head"]["ref"])
    if not m or (pull["head"]["repo"] or {}).get("full_name") != repo:
        return None
    task = m[1]
    try:
        t = gate.task(task)
        if t["attempt"] != int(m[2]) or t["state"] in FINISHED:
            return None
        # Requests made before the claim were never recorded, so a pull request that old can't be judged.
        old = pull["created_at"] < max(e["at"][:19] for e in gate.history() if (e["folder"], e["name"], e["op"]) == ("tasks", task, "claim")) + "Z"
        if sender != automatic.LOGIN:
            actors = gate.policy()["actors"]
            if not automatic.asks(comment["body"]) or sender not in {a.split(" via ")[0] for a in actors}:
                return None                     # a stranger can't spoil anyone's work
            need(not old, "this pull request is older than the current attempt; close it and open a new one")
            created = event["action"] == "created"
            why = slant(task, t, pull, [comment["body"]]) if created else "a review request was edited"
            if why and created and "owner" in actors.get(identity(comment), {}).get("roles", []):
                return None                     # the owner may ask what they like; it is no plain request, so it counts for nothing
            gate.record(task, gate.me, "asked", {"commit": pull["head"]["sha"], "id": comment["id"], "at": comment["created_at"], "slanted": why},
                        request=str(comment["id"]) if created else None, written=comment["created_at"] if rerun and not why else None)
            need(not why, f"{why}. No automatic review can accept this attempt any more")
            return None
        commit = automatic.finished(comment["body"])
        if old or comment["user"]["login"] != automatic.LOGIN or commit != t["commit"] or t["state"] != "checked":
            return None
        found = {r["id"] for r in pages(get, f"/repos/{repo}/pulls/{number}/reviews") if r["user"]["login"] == automatic.LOGIN and r["commit_id"] == commit}
        remarks = pages(get, f"/repos/{repo}/pulls/{number}/comments")
        findings = [automatic.finding(r) for r in remarks if r["pull_request_review_id"] in found]
        if not found:
            why = doubt(task, t, pull, issue, pages(get, f"{issue}/comments"), get) or slant(task, t, pull, requests(remarks))
            need(not why, f"the clean result does not count: {why}")
        gate.do(automatic.LOGIN, "review", task, commit=commit, revision=t["revision"], verdict="reject" if found else "accept", findings=findings)
        state = gate.advance(task)
        return {"ok": True, "result": {}, "state": state["state"], "commit": state["commit"], "evidence": state["evidence"]}
    except Repeated:
        return None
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
    data = json.dumps(answer, indent=1).replace("```", "'''").replace("@", "\\u0040")    # the same JSON, but quoting a request does not repeat it
    return f"{MARK.format(comment_id)}\n{head}\n\n<details><summary>Details</summary>\n\n```json\n{data}\n```\n\n</details>"


def main():
    """Entry point of the workflow."""
    with open(sys.argv[1]) as f:
        event = json.load(f)
    comment = event["comment"]
    token = os.environ.pop("GITHUB_TOKEN")
    gate = Gate(os.environ["RELAY_REMOTE"], os.environ["RELAY_DIR"])
    rerun = os.environ.get("RELAY_ATTEMPT") != "1"    # unknown counts as a rerun
    if event.get("issue", {}).get("pull_request"):
        answer = handle_pull(gate, event, lambda path: api("GET", path, token=token), rerun)
    else:
        answer = handle(gate, comment, rerun=rerun)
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
