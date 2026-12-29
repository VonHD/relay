"""The gate: applies the rules, keeps the ledger in git, runs the checks and merges.

The ledger is the branch `relay-ledger`: one JSON file per task, one commit per event. Every write
is a compare-and-swap push, so any number of gate processes can run and only one wins each event.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from . import rules, state
from .rules import Refused, Repeated, need

LEDGER = "refs/heads/relay-ledger"
MAIN = "refs/heads/main"
IDENTITY = {"GIT_AUTHOR_NAME": "relay-gate", "GIT_AUTHOR_EMAIL": "relay-gate@localhost", "GIT_COMMITTER_NAME": "relay-gate", "GIT_COMMITTER_EMAIL": "relay-gate@localhost", "TZ": "UTC"}
ACCEPTANCE = "relay_acceptance/test_acceptance.py"


NOTE_OPS = ("note", "confirm", "settle")
TASK_OPS = ("open", "claim", "resume", "suspend", "revise", "submit", "review", "approve", "takeover", "cancel", "undo")
DELEGATION_OPS = ("delegate", "revoke", "undo-all")
FOLDERS = ("tasks", "notes", "delegations", "changes")


def folder(op):
    return "notes" if op in NOTE_OPS else "delegations" if op in DELEGATION_OPS else "changes" if op == "adopt" else "tasks"


APPLY = {"tasks": rules.apply, "notes": rules.apply_note, "delegations": rules.apply_delegation, "changes": rules.apply_change}


def clock():
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())


def order(request):
    """A transport's id as a number. One that is not a number says nothing about order."""
    return int(request) if str(request).isdecimal() else 0


class Conflict(Exception):
    pass


class Gate:
    def __init__(self, remote, workdir, actor="relay-gate"):
        self.remote, self.dir, self.me = remote, Path(workdir), actor
        if not (self.dir / "HEAD").exists():
            subprocess.run(["git", "init", "-q", "--bare", str(self.dir)], check=True)

    # -- git --------------------------------------------------------------------------------------
    def git(self, *args, stdin=None, env=None, check=True, raw=False):
        r = subprocess.run(["git", "--git-dir", str(self.dir), *args], input=stdin, capture_output=True, env={**os.environ, **IDENTITY, **(env or {})})
        if check and r.returncode:
            raise RuntimeError(f"git {args[0]}: {r.stderr.decode().strip()}")
        return r.stdout if raw else r.stdout.decode().strip()

    def fetch(self, ref):
        """The remote's current commit for ref, fetched, or None if it does not exist."""
        out = self.git("ls-remote", self.remote, ref)
        if not out:
            return None
        commit = out.split()[0]
        self.git("fetch", "-q", "--no-tags", self.remote, f"+{ref}:refs/relay/seen/{ref.removeprefix('refs/heads/')}")
        return commit

    def push(self, commit, ref, expect):
        r = subprocess.run(["git", "--git-dir", str(self.dir), "push", "-q", "--porcelain", f"--force-with-lease={ref}:{expect or ''}", self.remote, f"{commit}:{ref}"], capture_output=True, text=True)
        if r.returncode:
            lost = any(w in r.stdout + r.stderr for w in ("stale info", "fetch first", "non-fast-forward", "cannot lock ref", "failed to update ref", "reference already exists"))
            if lost or self.git("ls-remote", self.remote, ref).split("\t")[0] != (expect or ""):
                raise Conflict(ref)
            raise RuntimeError(f"push to {ref} refused: {r.stderr.strip()}")

    def is_ancestor(self, a, b):
        return subprocess.run(["git", "--git-dir", str(self.dir), "merge-base", "--is-ancestor", a, b]).returncode == 0

    # -- ledger -----------------------------------------------------------------------------------
    def policy(self):
        main = self.fetch(MAIN)
        policy = json.loads(self.git("show", f"{main}:relay/policy.json"))
        policy["actors"][self.me] = {"roles": ["gate"], "provider": "relay"}
        return policy

    def read(self, name, tip, folder="tasks"):
        text = self.git("show", f"{tip}:{folder}/{name}.json", check=False) if tip else ""
        return json.loads(text) if text else None

    def task(self, task):
        need(rules.TASK_ID.fullmatch(task), "bad task name")
        t = self.read(task, self.fetch(LEDGER))
        need(t is not None, "no such task")
        return t

    def all(self, folder, tip):
        names = self.git("ls-tree", "--name-only", tip, f"{folder}/").splitlines() if tip else []
        return {Path(n).stem: self.read(Path(n).stem, tip, folder) for n in names}

    def tasks(self):
        return self.all("tasks", self.fetch(LEDGER))

    def notes(self):
        return self.all("notes", self.fetch(LEDGER))

    def record(self, name, actor, op, args, request=None, written=None):
        """Apply one event and store the result, retrying if another event got in first."""
        where = folder(op)
        need(rules.TASK_ID.fullmatch(name), f"bad {where[:-1]} name")
        for wait in range(12):
            policy, tip = self.policy(), self.fetch(LEDGER)
            events = self.history(tip) if tip else []
            if request and any(e.get("request") == request for e in events):
                raise Repeated("this request was already handled")
            # Whoever can rerun a workflow can replay an old request with its author's authority. One that
            # failed or was refused is not in the ledger, so its age is what shows that it is out of date.
            # Times are whole seconds, so the transport's increasing ids settle the order within one.
            need(not written or not any(rules.moment(e["at"]) > rules.moment(written) or order(e.get("request")) > order(request)
                                        for e in events if (e["folder"], e["name"]) == (where, name)), f"{name} changed after this was written; read it again and send a new request")
            need(where != "notes" or name.startswith(policy.get("note_prefix", "")), f"this repository is public: note names must start with {policy.get('note_prefix')} and hold synthetic text only")
            tables, now = {f: self.all(f, tip) for f in FOLDERS}, clock()
            # Read in the same turn as the write, so a delegation can't be overspent or outlive its end.
            known = {"now": now} if where == "delegations" else {"now": now, "tasks": tables["tasks"], "delegations": tables["delegations"]} if op == "merge" else {}
            new = APPLY[where](policy, tables[where].get(name), actor, op, {**args, **known})
            # The id matters: two identical events in the same second would otherwise be the same
            # commit, and git would tell both writers that their push succeeded.
            event = {"id": uuid.uuid4().hex, "folder": where, "name": name, "actor": actor, "op": op, "state": new.get("state"),
                     "attempt": new.get("attempt"), "commit": new.get("commit"), "why": args.get("why"), "request": request, "delegation": new.get("delegation")}
            tables[where][name] = new
            events += [{"at": now, **event}]
            files = {f"{where}/{name}.json": json.dumps(new, indent=1, sort_keys=True), "STATE.md": state.render(tables, events)}
            with tempfile.TemporaryDirectory() as d:
                index = {"GIT_INDEX_FILE": f"{d}/index"}
                self.git("read-tree", *([tip] if tip else ["--empty"]), env=index)
                for path, text in files.items():
                    blob = self.git("hash-object", "-w", "--stdin", stdin=text.encode())
                    self.git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=index)
                tree = self.git("write-tree", env=index)
            commit = self.git("commit-tree", tree, *(["-p", tip] if tip else []), stdin=f"{name}: {op} by {actor}\n\n{json.dumps(event)}\n".encode())
            try:
                self.push(commit, LEDGER, tip)
                return new
            except Conflict:
                time.sleep(0.05 * (wait + 1))
        raise RuntimeError("the ledger is too busy")

    def history(self, tip=None):
        tip = tip or self.fetch(LEDGER)
        if not tip:
            return []
        out = self.git("log", "--reverse", "--format=%aI%x00%b%x01", tip)
        rows = (r.strip().split("\0") for r in out.split("\x01") if r.strip())
        return [{"at": at, **json.loads(body)} for at, body in rows]

    def catchup(self, actor):
        """What happened since this account last did anything here, then the current state."""
        tip = self.fetch(LEDGER)
        return state.catchup(actor, {f: self.all(f, tip) for f in FOLDERS}, self.history(tip) if tip else [])

    # -- operations people and workers use --------------------------------------------------------
    def do(self, actor, op, task, request=None, written=None, **args):
        """An outside request. Events only the gate may record are refused here, whoever asks.
        `request` is the transport's own id for this delivery: the same id never acts twice.
        `written`, given for a repeat, is when it was first sent: it does not count once the task has moved on.
        It needs a numeric `request` that grows with every delivery."""
        need(op in TASK_OPS + NOTE_OPS + DELEGATION_OPS + ("adopt",), f"unknown request {op}")
        need(actor != self.me, "requests need an outside identity")
        if op in ("claim", "resume"):
            args["run"] = uuid.uuid4().hex
        if op == "submit" and "commit" not in args:
            args["commit"] = self.fetch(f"refs/heads/{rules.branch(task, self.task(task)['attempt'])}") or ""
        if op == "delegate":
            args.setdefault("at", clock())
        if op == "undo":
            t = self.task(task)
            need(t["state"] != "merged" or not t.get("before") or self.without(t, self.fetch(MAIN)), "later work changed the same lines, so undo it by hand")
        if op == "adopt":
            return self.adopt(actor, task, args, request, written)
        new = self.record(task, actor, op, args, request, written)
        return self.assignment(task, new) if op in ("claim", "resume") else new

    def repeated(self, actor, op, task, request):
        """The answer to a request handled before, for a caller that never received it."""
        last = [e for e in self.history() if e["name"] == task and e["folder"] == "tasks"][-1:]
        t = self.task(task)
        # Only while nothing has happened since: after that, the old run may no longer be the current one.
        return self.assignment(task, t) if op in ("claim", "resume") and t["author"] == actor and last and last[0].get("request") == request else {}

    def assignment(self, task, t):
        return {"task": task, "role": "author", "attempt": t["attempt"], "revision": t["revision"], "run": t["run"], "branch": rules.branch(task, t["attempt"]), "base": self.fetch(MAIN),
                "spec": t["spec"], "paths": t["paths"], "previous": t["evidence"], "corrections_left": t["max_corrections"] - t["corrections"]}

    def review_assignment(self, task):
        t = self.task(task)
        need(t["state"] == "checked", f"nothing to review while {t['state']}")
        return {"task": task, "role": "reviewer", "attempt": t["attempt"], "revision": t["revision"], "branch": rules.branch(task, t["attempt"]), "base": self.fetch(MAIN), "commit": t["commit"], "spec": t["spec"], "paths": t["paths"], "evidence": t["evidence"]}

    # -- what the gate does itself ----------------------------------------------------------------
    def advance(self, task):
        """Do whatever is the gate's own next step. Safe to repeat, and to call after a crash."""
        t = self.task(task)
        try:
            if t["state"] == "checking":
                t = self.record(task, self.me, "checked", {**{k: t[k] for k in ("commit", "attempt", "revision")}, **self.check(task, t)})
            if t["state"] == "reviewed":            # refused while the owner still has to approve
                t = self.record(task, self.me, "merge", {"before": self.fetch(MAIN)})
        except Refused:                         # another gate process already did this step
            t = self.task(task)
        return self.finish_merge(task, t) if t["state"] == "merging" else self.finish_undo(task, t) if t["state"] == "undoing" else t

    def finish_merge(self, task, t):
        for _ in range(5):
            main = self.fetch(MAIN)
            self.fetch(f"refs/heads/{rules.branch(task, t['attempt'])}")
            if self.is_ancestor(t["commit"], main):
                op = "merged"
            elif not self.is_ancestor(main, t["commit"]):
                op = "outdated"
            elif main != t["before"] or t.get("delegation") and not rules.active(self.policy(), self.read(t["delegation"], self.fetch(LEDGER), "delegations"), clock()):
                op = "withdrawn"
            else:
                try:
                    self.push(t["commit"], MAIN, main)
                except Conflict:
                    continue
                op = "merged"
            try:
                t = self.record(task, self.me, op, {"commit": t["commit"]})
            except Refused:
                return self.task(task)
            return self.advance(task) if op == "withdrawn" else t
        raise RuntimeError("main keeps moving")

    def without(self, t, main):
        """The files of main with this task's merge taken out again, or None if later work is in the way."""
        r = subprocess.run(["git", "--git-dir", str(self.dir), "merge-tree", "--write-tree", f"--merge-base={t['merged']}", main, t["before"]], capture_output=True, text=True)
        need(r.returncode in (0, 1), f"cannot undo: {r.stderr.strip()[:200]}")
        return r.stdout.split()[0] if r.returncode == 0 else None

    def finish_undo(self, task, t):
        """A new commit that takes the change out. History is never rewritten."""
        for _ in range(5):
            main = self.fetch(MAIN)
            t = self.task(task)         # after main: whatever undo is in main was recorded before it got there
            if t["state"] != "undoing":
                return t
            new = next((c for c in t.get("undo", []) if self.is_ancestor(c, main)), None)
            if not new:
                tree = self.without(t, main)
                need(tree, "later work changed the same lines, so undo it by hand")
                new = self.git("commit-tree", tree, "-p", main, stdin=f"Undo {task}\n\nTakes out {t['merged']}.\n".encode())
                try:
                    self.record(task, self.me, "taking_out", {"commit": new})
                except Refused:
                    return self.task(task)
                try:
                    self.push(new, MAIN, main)
                except Conflict:
                    continue
            try:
                return self.record(task, self.me, "undone", {"commit": new})
            except Refused:
                return self.task(task)
        raise RuntimeError("main keeps moving")

    def undo_all(self, actor, name):
        """After `undo-all` was recorded: take out everything merged under that delegation, newest first.
        Safe to repeat. Returns what was undone and what needs a person."""
        done, left = [], []
        for task, t in self.tasks().items():        # the gate may have stopped halfway through a merge
            if t.get("delegation") == name and t["state"] == "merging":
                self.advance(task)
        for e in reversed([e for e in self.history() if e["op"] == "merged"]):
            t = self.task(e["name"])
            if t.get("delegation") == name and t["state"] in ("merged", "undoing"):
                try:
                    if t["state"] == "merged":
                        self.do(actor, "undo", e["name"])
                    self.advance(e["name"])
                    done.append(e["name"])
                except Refused:
                    left.append(e["name"])
        return {"undone": done, "by_hand": left}

    def adopt(self, actor, number, args, request, written):
        """Put the owner's chosen commit of a pull request on main. Nothing about it is judged here: the
        owner's comment, on that exact commit, is the whole authority."""
        rules.apply_change(self.policy(), None, actor, "adopt", args)
        need(not written, "a rerun can't adopt anything; send a new comment")
        need(number.isdecimal(), "name the pull request by its number")
        main, head = self.fetch(MAIN), self.fetch(f"refs/pull/{number}/head")
        need(head == args["commit"], "that is not the pull request's latest commit")
        need(not self.is_ancestor(head, main), "this is already in main")
        need(self.is_ancestor(main, head), "main has moved; bring the pull request up to date, look again and send its new commit")
        self.push(head, MAIN, main)
        return self.record(number, actor, "adopt", args, request)

    def check(self, task, t):
        """Run the project's checks on exactly this commit. The code under test is not trusted."""
        policy, main = self.policy(), self.fetch(MAIN)
        problems, tests, output = [], 0, ""
        tip = self.fetch(f"refs/heads/{rules.branch(task, t['attempt'])}")
        if not tip or self.git("cat-file", "-t", t["commit"], check=False) != "commit" or not self.is_ancestor(t["commit"], tip):
            return {"ok": False, "problems": ["the submitted commit is no longer on its branch"], "tests": 0, "output": ""}
        base = self.git("merge-base", main, t["commit"], check=False)
        if not base:
            return {"ok": False, "problems": ["shares no history with main"], "tests": 0, "output": ""}
        fields = self.git("diff", "--raw", "--no-renames", "--no-abbrev", "-z", base, t["commit"]).split("\0")
        changed = [(meta.split()[1], path) for meta, path in zip(fields[::2], fields[1::2])]
        if not changed:
            problems.append("no changes")
        for mode, path in changed:
            if rules.under(path, rules.ALWAYS_PROTECTED) or not rules.under(path, t["paths"]):
                problems.append(f"changed outside the task: {path}")
            if mode in ("120000", "160000"):
                problems.append(f"links and submodules are not accepted: {path}")
            if set(path.split("/")) & set(policy.get("never_changed", [])):
                problems.append(f"files that steer agents or tests can't be changed by a task: {path}")
        if not problems:
            problems, tests, output = self.run_checks(policy, t, base)
        return {"ok": not problems, "problems": problems[:20], "tests": tests, "output": output[-3000:]}

    def run_checks(self, policy, t, base):
        top = Path(tempfile.mkdtemp(prefix="relay-check-"))
        try:
            tree = top / "tree"
            tree.mkdir()
            subprocess.run(["tar", "x", "-C", str(tree)], input=self.git("archive", t["commit"], raw=True), check=True)
            # Tests that main already has are restored, so a change cannot weaken them.
            protected = [p for p in policy["protected_tests"] if self.git("ls-tree", base, p.rstrip("/"))]
            if protected:
                subprocess.run(["tar", "x", "-C", str(tree)], input=self.git("archive", base, *protected, raw=True), check=True)
            (tree / ACCEPTANCE).parent.mkdir(exist_ok=True)
            (tree / ACCEPTANCE).write_text(t["acceptance"])
            env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(top), "PYTHONPATH": str(tree / policy["check"]["pythonpath"]), "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
            drop = {}
            if os.geteuid() == 0:               # never run a candidate's code as root
                subprocess.run(["chown", "-R", "nobody", str(top)], check=True)
                drop = {"user": "nobody", "group": "nogroup", "extra_groups": []}
            cmd = [sys.executable if c == "python3" else c for c in policy["check"]["command"]] + [ACCEPTANCE, f"--junitxml={top}/report.xml"]
            with open(top / "output.txt", "wb") as out:
                p = subprocess.Popen(cmd, cwd=tree, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True, **drop)
                try:
                    code = p.wait(policy["check"]["timeout"])
                except subprocess.TimeoutExpired:
                    code = None
                finally:
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    p.wait()
            output = (top / "output.txt").read_text(errors="replace")
            if code is None:
                return ["checks timed out"], 0, output
            try:
                cases = list(ET.parse(top / "report.xml").iter("testcase"))
            except (OSError, ET.ParseError):
                return ["checks ended without a report"], 0, output
            ran = [c for c in cases if c.find("skipped") is None]
            accepted = [c for c in ran if c.get("classname", "").startswith("relay_acceptance.") and c.find("failure") is None and c.find("error") is None]
            problems = []
            if code:
                problems.append("checks failed")
            elif len(accepted) < t["min_tests"]:
                problems.append(f"only {len(accepted)} of at least {t['min_tests']} acceptance tests passed")
            return problems, len(ran), output
        finally:
            shutil.rmtree(top, ignore_errors=True)
