"""Random orders of requests, late deliveries included, against the rules.

Each run plays several people and agents on one task. What they send may have been written against an older state:
a check that is still running, a review of an earlier scope, an approval of an earlier commit. A record kept apart from
the task state then judges every merge.
"""
import random

import pytest

from relay import rules
from relay.rules import Refused

POLICY = {
    "actors": {"owner": {"roles": ["owner"], "provider": "human"}, "a": {"roles": ["coordinator", "author", "reviewer"], "provider": "A"},
               "b": {"roles": ["coordinator", "author", "reviewer"], "provider": "B"}, "bot": {"roles": ["reviewer"], "provider": "B", "automatic": True},
               "gate": {"roles": ["gate"], "provider": "relay"}},
    "agent_paths": ["src/"], "owner_paths": ["src/owner/"], "max_corrections": 2, "cross_provider_review": True}
COMMITS = [c * 40 for c in "aaab"]     # the same commit is often sent again, because that is where mix-ups happen
AGENTS = ["a", "b"]


class World:
    def __init__(self, seed):
        self.r, self.t, self.trace, self.late, self.runs = random.Random(seed), None, [], [], []
        self.good, self.accepted, self.approved, self.slanted = {}, set(), set(), set()
        self.ask("a", "open", spec="s0", paths=["src/x.py"], acceptance="def test_x(): pass", needs_owner=self.r.random() < .5)

    def scope(self):
        return self.t["attempt"], self.t["revision"], self.t["commit"]

    def ask(self, actor, op, seen=None, **args):
        """`seen` is the scope the sender was looking at. The rules only get `args`."""
        before = self.t
        if actor == "bot":          # it knows the commit it read, but not the scope, so the transport names the current one
            args["revision"] = before["revision"]
        try:
            self.t = rules.apply(POLICY, before, actor, op, args)
        except Refused:
            return False
        self.trace.append((actor, op, {k: v[:7] if k == "commit" else v for k, v in args.items() if k in ("commit", "revision", "attempt", "run", "ok", "verdict", "slanted")}, self.t["state"]))
        self.judge(before, actor, op, args, seen)
        return True

    def ok(self, commit, revision):
        """Whether this commit really meets that scope. Nobody but the check can know."""
        return self.good.setdefault((commit, revision), self.r.random() < .6)

    def step(self):
        t, r = self.t, self.r
        who, commit = r.choice(AGENTS), r.choice(COMMITS)
        useful = {"open": "claim", "working": "submit", "failed": "submit", "checking": "check", "checked": "review", "reviewed": r.choice(["approve", "merge"]), "merging": "merged"}
        move = useful.get(t["state"], "takeover") if r.random() < .6 else r.choice(["claim", "resume", "suspend", "revise", "submit", "submit", "check", "check", "ask", "slant", "review", "review", "approve", "approve", "merge", "merge", "merged", "outdated", "takeover", "deliver", "deliver"])
        if move in ("claim", "resume"):
            self.runs.append((who, len(self.runs)))
            if not self.ask(who, move, run=self.runs[-1][1]):
                self.runs.pop()
        elif move in ("suspend", "submit") and self.runs:
            who, run = r.choice(self.runs[-3:] + self.runs[-1:] * 3)
            self.ask(who, move, run=run, **({"why": "limit"} if move == "suspend" else {"commit": commit}))
        elif move == "revise":
            self.ask(who, "revise", why="changed", spec=f"s{t['revision'] + 1}")
        elif move == "takeover" and r.random() < .4:
            self.ask(r.choice([who, "owner"]), "takeover", why="limit")
        elif move == "check" and t["state"] == "checking":
            ok = self.ok(t["commit"], t["revision"])
            self.send("gate", "checked", commit=t["commit"], attempt=t["attempt"], revision=t["revision"], ok=ok, problems=[], tests=1, output="")
        elif move in ("ask", "slant") and t["commit"]:
            self.ask("gate", "asked", commit=t["commit"], id=1, at="now", slanted="yes" if move == "slant" and r.random() < .2 else None)
        elif move == "review" and t["state"] == "checked":
            self.send(r.choice([*AGENTS, "bot"]), "review", commit=t["commit"], revision=t["revision"], verdict=r.choice(["accept", "accept", "reject"]))
        elif move == "approve" and t["commit"]:
            self.send(r.choice(["owner", "owner", who]), "approve", commit=t["commit"])
        elif move in ("merge", "outdated"):
            self.ask("gate", move)
        elif move == "merged" and t["commit"]:
            self.ask("gate", "merged", commit=t["commit"])
        elif move == "deliver" and self.late:
            actor, op, args = self.late.pop(r.randrange(len(self.late)))
            self.ask(actor, op, **args)

    def send(self, actor, op, **args):
        """Now, or later, when the task may have moved on."""
        args["seen"] = self.scope()
        if self.r.random() < .5:
            self.late.append((actor, op, args))
        else:
            self.ask(actor, op, **args)

    def judge(self, before, actor, op, args, seen):
        t, scope = self.t, self.scope()
        if op == "review" and args["verdict"] == "accept":
            assert actor != t["author"] and POLICY["actors"][actor]["provider"] != POLICY["actors"][t["author"]]["provider"], "someone reviewed their own side's work"
            assert seen[1:] == scope[1:], "a review of an earlier scope or commit was counted for this one"
            assert actor != "bot" or t["attempt"] not in self.slanted, "an automatic review counted after a slanted request"
            self.accepted.add(scope)
        if op == "asked" and args["slanted"]:
            self.slanted.add(t["attempt"])
        if op == "approve":
            assert actor == "owner", "someone else approved"
            # The phone command names only the commit. The same code under a new scope can still take an earlier approval.
            assert seen[2] == scope[2], "an approval of another commit was counted for this one"
            self.approved.add(scope)
        if before:
            assert op in ("takeover", "claim") or t["author"] == before["author"], "the task changed hands without a takeover"
            assert t["needs_owner"] or not before["needs_owner"], "the owner's approval was dropped"
            assert t["corrections"] >= before["corrections"] or actor == "owner", "corrections were forgotten"
        if op == "submit":
            assert (actor, args["run"]) == self.runs[-1], "an interrupted run submitted"
        if op == "checked":
            assert args["ok"] == self.ok(t["commit"], t["revision"]), "a check of an earlier scope was counted for this one"
        if t["state"] == "merging":
            assert self.ok(t["commit"], t["revision"]) and scope in self.accepted, "unchecked or unreviewed work reached main"
            assert not t["needs_owner"] or scope in self.approved, "the owner did not approve this"


def test_no_order_of_requests_breaks_the_rules():
    merged = 0
    for seed in range(5000):
        w = World(seed)
        for _ in range(60):
            try:
                w.step()
            except AssertionError as e:
                pytest.fail(f"seed {seed}: {e}\n" + "\n".join(map(str, w.trace)))
            if w.t["state"] == "merged":
                merged += 1
                break
    assert merged > 200, "the runs never got far enough to prove anything"


def test_a_late_automatic_review_of_a_replaced_commit_does_not_count():
    """The reviewer is still reading commit a for the old scope. Another commit in between must not hide that."""
    a, b = "a" * 40, "b" * 40
    t = None
    good = dict(ok=True, problems=[], tests=1, output="")
    for actor, op, args in [("a", "open", dict(spec="old", paths=["src/x.py"], acceptance="def test_x(): pass")), ("a", "claim", dict(run=1)),
                            ("a", "submit", dict(run=1, commit=a)), ("gate", "checked", dict(commit=a, attempt=1, revision=0, **good)),
                            ("gate", "asked", dict(commit=a, id=1, at="1")), ("a", "submit", dict(run=1, commit=b)),
                            ("a", "revise", dict(why="changed", spec="new")), ("a", "resume", dict(run=2)),
                            ("a", "submit", dict(run=2, commit=a)), ("gate", "checked", dict(commit=a, attempt=1, revision=1, **good))]:
        t = rules.apply(POLICY, t, actor, op, args)
    with pytest.raises(Refused, match="old scope"):
        rules.apply(POLICY, t, "gate", "asked", dict(commit=a, id=2, at="2"))
