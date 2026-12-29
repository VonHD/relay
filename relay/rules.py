"""The rules, as one pure function: (task state, who, what) -> new task state, or Refused.

No git, no network, no provider names. `actor` must come from the transport (an authenticated
account), never from something an agent wrote.
"""
import ast
import hashlib
import re
from copy import deepcopy
from datetime import datetime, timedelta

TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,39}")
COMMIT = re.compile(r"[0-9a-f]{40}")
ALWAYS_PROTECTED = ("relay/", ".github/")
FINISHED = ("merged", "cancelled", "undoing", "undone")


class Refused(Exception):
    pass


class Repeated(Refused):
    """This very request was already handled. Whoever delivers it again must not cause it again."""


def need(ok, why):
    if not ok:
        raise Refused(why)


def under(path, prefixes):
    return any(path == p or path.startswith(p if p.endswith("/") else p + "/") for p in prefixes)


def branch(task, attempt):
    return f"relay/{task}/a{attempt}"


def count_tests(source):
    return sum(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test") for n in ast.walk(ast.parse(source)))


def role(policy, actor, *roles):
    who = policy["actors"].get(actor)
    need(who and set(who["roles"]) & set(roles), f"{actor} is not {' or '.join(roles)}")
    return who


def scope(policy, paths, acceptance):
    """What a task may cover, whoever asks. Returns the number of acceptance tests."""
    need(paths and all(isinstance(p, str) and p and not p.startswith("/") and ".." not in p.split("/") for p in paths), "paths must be relative")
    need(all(under(p, policy["agent_paths"]) for p in paths), f"agents may only change {policy['agent_paths']}")
    need(not any(under(p, ALWAYS_PROTECTED) for p in paths), f"{ALWAYS_PROTECTED} can never be changed by a task")
    try:
        tests = count_tests(acceptance)
    except SyntaxError as e:
        raise Refused(f"acceptance tests do not parse: {e}")
    need(tests, "acceptance needs at least one test")
    return tests


def touches_owner_paths(policy, paths):
    return any(under(p, policy["owner_paths"]) or under(o, [p]) for p in paths for o in policy["owner_paths"])


def open_task(policy, t, actor, a):
    role(policy, actor, "coordinator", "owner")
    need(t is None, "a task with this name already exists")
    paths, tests = a["paths"], scope(policy, a["paths"], a["acceptance"])
    limit = int(a.get("max_corrections", policy["max_corrections"]))
    need(0 <= limit <= policy["max_corrections"], f"at most {policy['max_corrections']} corrections")
    reserved = bool(a.get("needs_owner"))       # someone wants the owner to see this one, so no delegation covers it
    owner = reserved or bool(policy.get("owner_approves")) or touches_owner_paths(policy, paths)
    return {"state": "open", "spec": a["spec"], "acceptance": a["acceptance"], "min_tests": tests, "paths": paths, "max_corrections": limit,
            "needs_owner": owner, "reserved": reserved, "delegation": None, "production": bool(a.get("production")), "attempt": 0, "corrections": 0, "revision": 0,
            "author": None, "run": None, "paused": None, "commit": None, "evidence": None, "review": None, "approved": None, "merged": None}


def claim(policy, t, actor, a):
    role(policy, actor, "author")
    need(t["state"] == "open", f"task is {t['state']}" + (f", held by {t['author']}" if t["author"] else ""))
    t.update(state="working", author=actor, attempt=t["attempt"] + 1, run=a["run"], paused=None, asked=None, slanted=None)


def resume(policy, t, actor, a):
    """The holder restarts its own interrupted work. The interrupted process can no longer submit."""
    need(actor == t["author"], f"task is held by {t['author']}")
    need(t["state"] in ("working", "failed"), f"nothing to resume while {t['state']}")
    t.update(run=a["run"], paused=None)


def suspend(policy, t, actor, a):
    """The holder says it has stopped, for example at a usage limit. It keeps the task."""
    need(actor == t["author"] and a["run"] == t["run"], "only the current run can suspend this task")
    need(t["state"] in ("working", "failed"), f"nothing to suspend while {t['state']}")
    t["paused"] = {"why": str(a["why"])[:200], "until": a.get("until")}


def revise(policy, t, actor, a):
    """Change what is asked, keeping the task and its holder. Work done to the old scope can no longer be
    submitted, reviewed or approved: the holder must resume, which is how it receives the new scope."""
    who = role(policy, actor, "owner", *([] if t["production"] else ["coordinator"]))
    need(t["state"] not in ("escalated", "merging", *FINISHED), f"task is {t['state']}")
    need(a.get("why"), "say why")
    need(any(k in a for k in ("spec", "paths", "acceptance")), "give a new spec, paths or acceptance")
    new = {k: a.get(k, t[k]) for k in ("spec", "paths", "acceptance")}
    tests = scope(policy, new["paths"], new["acceptance"])
    need("owner" in who["roles"] or all(under(p, t["paths"]) for p in new["paths"]), "only the owner can let a task change more files")
    t.update(new, min_tests=tests, needs_owner=t["needs_owner"] or touches_owner_paths(policy, new["paths"]), revision=t["revision"] + 1,
             state="open" if t["state"] == "open" else "working", superseded=[*t.get("superseded", []), *t.get("tried", []), *([t["commit"]] if t["commit"] else [])], tried=[], asked=None, run=None, commit=None, evidence=None, review=None, approved=None)


def submit(policy, t, actor, a):
    need(actor == t["author"], f"task is held by {t['author']}")
    need(a["run"] == t["run"], "not the current run of this task")
    need(t["state"] in ("working", "failed", "checked", "reviewed"), f"cannot submit while {t['state']}")
    need(COMMIT.fullmatch(a["commit"]), "needs a full commit id")
    need(t["state"] != "failed" or a["commit"] != t["commit"], "this commit already failed")
    t.update(state="checking", commit=a["commit"], tried=[*t.get("tried", []), a["commit"]], paused=None, evidence=None, review=None, approved=None)


def fail(t, evidence):
    t["corrections"] += 1
    t.update(state="escalated" if t["corrections"] > t["max_corrections"] else "failed", evidence=evidence)


def checked(policy, t, actor, a):
    role(policy, actor, "gate")
    # The same commit can be submitted again under a new scope while its first check is still running.
    need(t["state"] == "checking" and all(a[k] == t[k] for k in ("commit", "attempt", "revision")), "result is for something no longer being checked")
    evidence = {k: a[k] for k in ("commit", "ok", "problems", "tests", "output")}
    if a["ok"]:
        t.update(state="checked", evidence=evidence)
    else:
        fail(t, evidence)


def asked(policy, t, actor, a):
    """The author asked an automatic reviewer to look. Its result only counts for a plain request, because a
    slanted one can produce a clean result that looks the same. One slanted request spoils the whole attempt."""
    role(policy, actor, "gate")
    need(t["state"] not in ("open", *FINISHED), f"task is {t['state']}")
    if a.get("slanted"):
        t["slanted"] = str(a["slanted"])[:300]
        if t["state"] == "reviewed" and policy["actors"][t["review"]["by"]].get("automatic"):
            t.update(state="checked", review=None, approved=None)
    else:
        need(t["state"] == "checked" and a["commit"] == t["commit"], "ask for the review once this commit has passed its checks")
        need(a["commit"] not in t.get("superseded", []), "a review of this commit may still be running for the old scope; make a new commit")
        t["asked"] = {"commit": a["commit"], "id": a["id"], "at": a["at"]}


def review(policy, t, actor, a):
    who = role(policy, actor, "reviewer")
    need(t["state"] == "checked", f"nothing to review while {t['state']}")
    need(actor != t["author"], "the author cannot review its own work")
    if policy.get("cross_provider_review", True):
        need(who["provider"] != policy["actors"][t["author"]]["provider"], "the reviewer must be from a different provider")
    need(a["commit"] == t["commit"], "review is for a different commit")
    need(a.get("revision", 0) == t["revision"], "review is for an earlier scope of this task; read it again and name its revision")
    need(a["verdict"] in ("accept", "reject"), "verdict is accept or reject")
    if who.get("automatic") and a["verdict"] == "accept":
        need(not t.get("slanted"), f"this attempt can't be accepted by an automatic reviewer: {t.get('slanted')}")
        need((t.get("asked") or {}).get("commit") == t["commit"], "no plain review request was recorded for this commit")
        t["needs_owner"] = True     # nobody has shown yet that an automatic review can replace the owner's look
    result = {"by": actor, "provider": who["provider"], "commit": a["commit"], "verdict": a["verdict"], "findings": a.get("findings", [])}
    t["review"] = result
    if a["verdict"] == "accept":
        t.update(state="reviewed", needs_owner=t["needs_owner"] or bool(policy.get("owner_approves")))
    else:
        fail(t, {"commit": t["commit"], "ok": False, "problems": ["rejected in review", *map(str, result["findings"])], "tests": 0, "output": ""})


def approve(policy, t, actor, a):
    role(policy, actor, "owner")
    need(t["state"] == "reviewed", f"nothing to approve while {t['state']}")
    need(a["commit"] == t["commit"], "approval is for a different commit")
    t["approved"] = {"by": actor, "commit": a["commit"]}


def merge(policy, t, actor, a):
    role(policy, actor, "gate")
    need(t["state"] == "reviewed", f"cannot merge while {t['state']}")
    if (t["needs_owner"] or policy.get("owner_approves")) and (t["approved"] or {}).get("commit") != t["commit"]:
        t["delegation"] = delegated(policy, t, a.get("delegations", {}), a.get("tasks", {}), a.get("now"))
        need(t["delegation"], "waiting for the owner to approve this commit")
    t.update(state="merging", before=a.get("before"))


def withdrawn(policy, t, actor, a):
    """The merge was decided but has not happened, and its delegation ended or main moved. Decide again."""
    role(policy, actor, "gate")
    need(t["state"] == "merging", "not merging")
    t.update(state="reviewed", delegation=None, before=None)


def merged(policy, t, actor, a):
    role(policy, actor, "gate")
    need(t["state"] == "merging" and a["commit"] == t["commit"], "not merging this commit")
    t.update(state="merged", merged=a["commit"])


def undo(policy, t, actor, a):
    role(policy, actor, "owner")
    need(t["state"] == "merged", f"nothing to undo while {t['state']}")
    need(t.get("before"), "the ledger does not say what main was before this merge, so undo it by hand")
    t["state"] = "undoing"


def taking_out(policy, t, actor, a):
    """A commit about to be pushed. If the gate stops there, it can tell later whether the undo happened.
    All are kept, because two gate processes may each prepare one."""
    role(policy, actor, "gate")
    need(t["state"] == "undoing", "not undoing")
    t["undo"] = [*t.get("undo", []), a["commit"]]


def undone(policy, t, actor, a):
    role(policy, actor, "gate")
    need(t["state"] == "undoing", "not undoing")
    t.update(state="undone", undone=a["commit"])


def outdated(policy, t, actor, a):
    """Main moved under a finished change. The author updates it; this is not a correction."""
    role(policy, actor, "gate")
    need(t["state"] == "merging", "not merging")
    t.update(state="working", delegation=None, evidence=None, review=None, approved=None)


def takeover(policy, t, actor, a):
    """The only way a claim ends without its holder. Silence alone never gets here."""
    role(policy, actor, "owner", *([] if t["production"] else ["coordinator"]))
    need(t["state"] not in ("open", "merging", *FINISHED), f"task is {t['state']}")
    need(a.get("why"), "say why")
    need(t["state"] != "escalated" or "owner" in policy["actors"][actor]["roles"], "only the owner can reopen an escalated task")
    if t["state"] == "escalated":
        t["corrections"] = 0
    t.update(state="open", author=None, run=None, paused=None, evidence=None, review=None, approved=None, commit=None)


def cancel(policy, t, actor, a):
    role(policy, actor, "owner", *([] if t["production"] else ["coordinator"]))
    need(t["state"] not in ("merging", *FINISHED), f"task is {t['state']}")
    t["state"] = "cancelled"


OPS = {f.__name__: f for f in (claim, resume, suspend, revise, submit, checked, asked, review, approve, merge, withdrawn, merged, undo, taking_out, undone, outdated, takeover, cancel)}


def apply(policy, task, actor, op, args):
    """Return the new state. The input is never changed, so a refusal leaves nothing behind."""
    try:
        if op == "open":
            return {**open_task(policy, task, actor, args), "seq": 1}
        need(op in OPS, f"unknown operation {op}")
        need(task is not None, "no such task")
        new = deepcopy(task)
        OPS[op](policy, new, actor, args)
        new["seq"] += 1
        return new
    except (KeyError, TypeError, ValueError) as e:
        raise Refused(f"malformed request: {e!r}")


# -- delegations: the owner lets reviewed work merge for a while ------------------------------------
def moment(text):
    return datetime.fromisoformat(text)


def active(policy, d, now):
    return bool(policy.get("delegation") and d and not d["ended"] and moment(d["at"]) <= moment(now) < moment(d["until"]))


def delegated(policy, t, delegations, tasks, now):
    """The delegation that lets this reviewed task merge without the owner's approval, or None.
    It replaces only that approval. Checks, scope, corrections and review by another provider stay as they are."""
    if t.get("reserved", True) or t["production"] or touches_owner_paths(policy, t["paths"]):
        return None
    by = policy["actors"].get(t["review"]["by"], {})
    if t["review"]["commit"] != t["commit"] or by.get("provider") in (None, policy["actors"][t["author"]]["provider"]):
        return None
    for name, d in delegations.items():
        used = sum(x.get("delegation") == name for x in tasks.values())
        if active(policy, d, now) and used < d["merges"] and all(under(p, d["paths"]) for p in t["paths"]) and (d["automatic_review"] or not by.get("automatic")):
            return name
    return None


def apply_delegation(policy, d, actor, op, a):
    """`now` and `at` come from the transport. The time runs from when the owner wrote the request, so a
    request that is carried out late does not last longer."""
    try:
        if op == "delegate":
            role(policy, actor, "owner")
            most = policy.get("delegation")
            need(most, "the policy does not allow delegation")
            need(d is None, "this name was used before; choose a new one")
            terms = {k: v for k, v in a.items() if k not in ("at", "now")}
            need(set(terms) == {"hours", "merges", "paths", "automatic_review"}, "give exactly hours, merges, paths and automatic_review")
            need(type(terms["hours"]) is int and 1 <= terms["hours"] <= most["max_hours"], f"hours is 1 to {most['max_hours']}")
            need(type(terms["merges"]) is int and 1 <= terms["merges"] <= most["max_merges"], f"merges is 1 to {most['max_merges']}")
            need(type(terms["automatic_review"]) is bool, "automatic_review is true or false")
            need(isinstance(terms["paths"], list), "paths is a list")
            scope(policy, terms["paths"], "def test(): pass")
            need(all(under(p, most["paths"]) for p in terms["paths"]), f"only {most['paths']} can be delegated")
            until = moment(a["at"]) + timedelta(hours=terms["hours"])
            need(moment(a["now"]) < until, "this has already run out")
            return {**terms, "by": actor, "at": a["at"], "until": until.isoformat(), "ended": None, "seq": 1}
        need(d is not None, "no such delegation")
        new = deepcopy(d)
        if op == "revoke":
            role(policy, actor, "owner", "coordinator")     # stopping early is always safe
            need(not d["ended"], "it was already ended")
        elif op == "undo-all":
            role(policy, actor, "owner")
        else:
            raise Refused(f"unknown operation {op}")
        new["ended"] = d["ended"] or {"by": actor, "at": a["now"]}
        new["seq"] += 1
        return new
    except (KeyError, TypeError, ValueError) as e:
        raise Refused(f"malformed request: {e!r}")


def apply_change(policy, c, actor, op, a):
    """The owner puts one exact commit of a pull request on main. This is how the gate itself changes."""
    role(policy, actor, "owner")
    need(COMMIT.fullmatch(str(a.get("commit"))), "needs the full commit id, all 40 characters")
    return {"state": "adopted", "commit": a["commit"], "by": actor, "seq": c["seq"] + 1 if c else 1}


# -- shared notes: what every assistant should know, whichever one Von talks to ----------------------
KINDS = ("decision", "commitment", "question", "fact")


def note_id(n):
    """Names the exact words, so a confirmation cannot land on text that changed meanwhile."""
    return hashlib.sha256(f"{n['kind']}\0{n['text']}".encode()).hexdigest()


def apply_note(policy, n, actor, op, a):
    try:
        who = role(policy, actor, "owner", "coordinator", "author", "reviewer")
        owner = "owner" in who["roles"]
        if op == "note":
            need(a["kind"] in KINDS, f"kind is one of {', '.join(KINDS)}")
            need(isinstance(a["text"], str) and 0 < len(a["text"]) <= 2000, "text must be 1 to 2000 characters")
            need(owner or a["kind"] in ("question", "fact") or "coordinator" in who["roles"], "only a coordinator can report a decision or commitment")
            need(owner or not (n and n["confirmed_by"]), "the owner confirmed this one; propose the change under a new name")
            return {"kind": a["kind"], "text": a["text"], "by": actor, "confirmed_by": actor if owner else None, "settled": None, "seq": n["seq"] + 1 if n else 1}
        need(n is not None, "no such note")
        new = deepcopy(n)
        if op == "confirm":
            role(policy, actor, "owner")
            need(a["commit"] == note_id(n), "the text has changed; read it again")
            new["confirmed_by"] = actor
        elif op == "settle":
            need(owner or "coordinator" in who["roles"], "only a coordinator or the owner can settle a note")
            need(owner or not n["confirmed_by"], "the owner confirmed this one, so only the owner can end it")
            need(a.get("answer"), "say how it was settled")
            new["settled"] = {"by": actor, "answer": str(a["answer"])[:2000]}
        else:
            raise Refused(f"unknown operation {op}")
        new["seq"] += 1
        return new
    except (KeyError, TypeError, ValueError) as e:
        raise Refused(f"malformed request: {e!r}")
