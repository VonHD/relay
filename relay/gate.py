"""The gate: applies the rules, keeps the ledger in git, runs the checks and merges.

The ledger is the branch `relay-ledger`: one JSON file per task, one commit per event. Every write
is a compare-and-swap push, so any number of gate processes can run and only one wins each event.
"""
import json
import os
import shutil
import signal
import stat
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
GIVE_UP = 1800         # seconds. Longer than one run of the gate can take on GitHub
ACCEPTANCE = "relay_acceptance/test_acceptance.py"


NOTE_OPS = ("note", "confirm", "settle")
TASK_OPS = ("open", "claim", "resume", "suspend", "revise", "submit", "review", "approve", "takeover", "cancel")
DELEGATION_OPS = ("delegate", "revoke")
FOLDERS = ("tasks", "notes", "delegations", "changes")


def folder(op):
    return "notes" if op in NOTE_OPS else "delegations" if op in DELEGATION_OPS else "changes" if op == "adopt" else "tasks"


APPLY = {"tasks": rules.apply, "notes": rules.apply_note, "delegations": rules.apply_delegation, "changes": rules.apply_change}


def clock():
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())


def order(request):
    """A transport's id as a number. One that is not a number says nothing about order."""
    return int(request) if str(request).isdecimal() else 0


def own_file(path, owner, limit=20_000_000):
    """What the code under test left in a plain file of its own. Anything else could lead to somebody else's file, or block."""
    with open(path, "rb", opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as f:
        s = os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_uid != owner or s.st_size > limit:
            raise ValueError("not a plain file of its own")
        return f.read(limit)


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

    def remote_commit(self, ref):
        """ls-remote also lists refs that only end in this name, such as refs/heads/x/refs/heads/main."""
        rows = (r.split("\t") for r in self.git("ls-remote", self.remote, ref).splitlines())
        return next((commit for commit, name in rows if name == ref), None)

    def fetch(self, ref):
        """The remote's current commit for ref, fetched, or None if it does not exist."""
        commit = self.remote_commit(ref)
        if not commit:
            return None
        self.git("fetch", "-q", "--no-tags", self.remote, f"+{ref}:refs/relay/seen/{ref.removeprefix('refs/heads/')}")
        return commit

    def push(self, commit, ref, expect):
        r = subprocess.run(["git", "--git-dir", str(self.dir), "push", "-q", "--porcelain", f"--force-with-lease={ref}:{expect or ''}", self.remote, f"{commit}:{ref}"], capture_output=True, text=True)
        if r.returncode and self.remote_commit(ref) != commit:      # it may have arrived although the answer did not
            lost = any(w in r.stdout + r.stderr for w in ("stale info", "fetch first", "non-fast-forward", "cannot lock ref", "failed to update ref", "reference already exists"))
            if lost or self.remote_commit(ref) != (expect or None):
                raise Conflict(ref)
            raise RuntimeError(f"push to {ref} refused: {r.stderr.strip()}")

    def is_ancestor(self, a, b):
        """Not knowing is an error, not a no: whoever deletes a branch would otherwise decide the answer."""
        r = subprocess.run(["git", "--git-dir", str(self.dir), "merge-base", "--is-ancestor", a, b], capture_output=True, text=True)
        if r.returncode not in (0, 1):
            raise RuntimeError(f"cannot compare {a[:7]} with {b[:7]}: {r.stderr.strip()}")
        return r.returncode == 0

    def has(self, commit):
        return self.git("cat-file", "-t", commit, check=False) == "commit"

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

    def record(self, name, actor, op, args, request=None, written=None, sent=None):
        """Apply one event and store the result, retrying if another event got in first."""
        where = folder(op)
        need(rules.TASK_ID.fullmatch(name), f"bad {where[:-1]} name")
        for wait in range(12):
            policy, tip = self.policy(), self.fetch(LEDGER)
            events = self.history(tip) if tip else []
            if request and any(e.get("request") == request for e in events):
                raise Repeated("this request was already handled")
            # The owner may have changed their mind since. Neither has a task whose later history would show it.
            need(not written or op not in ("delegate", "adopt"), f"a rerun can't {op} anything; send a new comment")
            # Whoever can rerun a workflow can replay an old request with its author's authority. One that
            # failed or was refused is not in the ledger, so its age is what shows that it is out of date.
            # Times are whole seconds, so the transport's increasing ids settle the order within one.
            need(not written or not any(rules.moment(e["at"]) > rules.moment(written) or order(e.get("request")) > order(request)
                                        for e in events if (e["folder"], e["name"]) == (where, name)), f"{name} changed after this was written; read it again and send a new request")
            # An approval names a commit, not a scope. While it waited in a queue, the same commit may have been accepted for another one.
            need(not sent or op != "approve" or not any((rules.moment(e["at"]), order(e.get("request"))) > (rules.moment(sent), order(request))
                                                        for e in events if (e["folder"], e["name"], e["op"]) == (where, name, "revise")), f"what {name} asks for changed after this was written; read it again and approve again")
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
    def do(self, actor, op, task, request=None, written=None, sent=None, **args):
        """An outside request. Events only the gate may record are refused here, whoever asks.
        `request` is the transport's own id for this delivery: the same id never acts twice.
        `written`, given for a repeat, is when it was first sent: it does not count once the task has moved on.
        `sent` is when any delivery was first sent, for what depends on what its author could have read.
        It needs a numeric `request` that grows with every delivery."""
        need(op in TASK_OPS + NOTE_OPS + DELEGATION_OPS + ("adopt",), f"unknown request {op}")
        need(actor != self.me, "requests need an outside identity")
        if op in ("claim", "resume"):
            args["run"] = uuid.uuid4().hex
        if op == "submit" and "commit" not in args:
            args["commit"] = self.fetch(f"refs/heads/{rules.branch(task, self.task(task)['attempt'])}") or ""
        if op == "delegate":
            args.setdefault("at", clock())
        if op == "adopt":
            return self.adopt(actor, task, args, request, written)
        new = self.record(task, actor, op, args, request, written, sent)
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
                t = self.record(task, self.me, "merge", {})
        except Refused:                         # another gate process already did this step
            t = self.task(task)
        return self.finish_merge(task, t) if t["state"] == "merging" else t

    def finish_merge(self, task, t):
        for _ in range(5):
            main = self.fetch(MAIN)
            self.fetch(f"refs/heads/{rules.branch(task, t['attempt'])}")
            if not self.has(t["commit"]):
                # Its branch was replaced. All of main is here, so it is not in main either, but another gate may be about to put it there.
                began = max(e["at"] for e in self.history() if (e["folder"], e["name"], e["op"]) == ("tasks", task, "merge"))
                need((rules.moment(clock()) - rules.moment(began)).total_seconds() > GIVE_UP, f"the branch of {task} was replaced after the decision to merge; ask for `/relay advance {task}` in half an hour, and it goes back to its author")
                op = "outdated"
            elif self.is_ancestor(t["commit"], main):
                op = "merged"
            # The paths were compared with the main of that moment. A commit that already holds a later main could undo parts of it.
            elif t["evidence"].get("main") != main or not self.is_ancestor(main, t["commit"]):
                op = "outdated"
            else:
                try:
                    self.push(t["commit"], MAIN, main)
                except Conflict:
                    continue
                op = "merged"
            try:
                return self.record(task, self.me, op, {"commit": t["commit"]})
            except Refused:
                return self.task(task)
        raise RuntimeError("main keeps moving")

    def adopt(self, actor, number, args, request, written):
        """Put the owner's chosen commit of a pull request on main. Nothing about it is judged here: the
        owner's comment, on that exact commit, is the whole authority."""
        rules.apply_change(self.policy(), None, actor, "adopt", args)
        need(number.isdecimal(), "name the pull request by its number")
        main, head = self.fetch(MAIN), self.fetch(f"refs/pull/{number}/head")
        need(head == args["commit"], "that is not the pull request's latest commit")
        need(not self.is_ancestor(head, main), "this is already in main")
        need(self.is_ancestor(main, head), "main has moved; bring the pull request up to date, look again and send its new commit")
        done = self.record(number, actor, "adopt", args, request, written)       # first, because the change may touch the policy itself
        try:
            self.push(head, MAIN, main)
        except Conflict:
            raise Refused("main moved at the same moment, so nothing was changed; bring the pull request up to date and send its new commit") from None
        return done

    def check(self, task, t):
        """Run the project's checks on exactly this commit. The code under test is not trusted."""
        policy, main = self.policy(), self.fetch(MAIN)
        problems, tests, output = [], 0, ""
        tip = self.fetch(f"refs/heads/{rules.branch(task, t['attempt'])}")
        if not tip or not self.has(t["commit"]) or not self.is_ancestor(t["commit"], tip):
            return {"ok": False, "problems": ["the submitted commit is no longer on its branch"], "tests": 0, "output": ""}
        base = self.git("merge-base", main, t["commit"], check=False)
        if not base:
            return {"ok": False, "problems": ["shares no history with main"], "tests": 0, "output": ""}
        fields = self.git("diff", "--raw", "--no-renames", "--no-abbrev", "-z", base, t["commit"], raw=True).decode(errors="replace").strip().split("\0")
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
        return {"ok": not problems, "problems": problems[:20], "tests": tests, "output": output[-3000:], "main": main}

    def unpack(self, commit, tree, *paths):
        """Every file, as a checkout would have it. `git archive` would obey a .gitattributes that hides some."""
        with tempfile.TemporaryDirectory() as d:
            index = {"GIT_INDEX_FILE": f"{d}/index"}
            self.git("read-tree", commit, env=index)
            files = self.git("ls-files", "-z", "--", *paths, env=index, raw=True)
            self.git(f"--work-tree={tree}", "checkout-index", "-q", "-f", "-z", "--stdin", stdin=files, env=index)

    def run_checks(self, policy, t, base):
        top = Path(tempfile.mkdtemp(prefix="relay-check-"))
        try:
            top.chmod(0o711)                    # the code under test owns `home` and nothing else, so it can't replace what the gate reads
            home = top / "home"
            tree = home / "tree"
            tree.mkdir(parents=True)
            self.unpack(t["commit"], tree)
            # Tests that main already has are restored, so a change cannot weaken them.
            protected = [p for p in policy["protected_tests"] if self.git("ls-tree", base, p.rstrip("/"))]
            if protected:
                self.unpack(base, tree, *protected)
            (tree / ACCEPTANCE).parent.mkdir(exist_ok=True)
            (tree / ACCEPTANCE).write_text(t["acceptance"])
            env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(home), "PYTHONPATH": str(tree / policy["check"]["pythonpath"]), "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
            drop = {}
            if os.geteuid() == 0:               # never run a candidate's code as root
                subprocess.run(["chown", "-R", "nobody", str(home)], check=True)
                drop = {"user": "nobody", "group": "nogroup", "extra_groups": []}
            cmd = [sys.executable if c == "python3" else c for c in policy["check"]["command"]] + [ACCEPTANCE, f"--junitxml={home}/report.xml"]
            with open(top / "output.txt", "w+b", opener=lambda path, flags: os.open(path, flags, 0o600)) as out:
                owner = home.stat().st_uid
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
                out.seek(max(0, out.seek(0, os.SEEK_END) - 12000))
                output = out.read().decode(errors="replace")
            if code is None:
                return ["checks timed out"], 0, output
            try:
                cases = list(ET.fromstring(own_file(home / "report.xml", owner)).iter("testcase"))
            except (OSError, ValueError, ET.ParseError):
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
