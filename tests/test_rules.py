"""Every rule on its own, without git: who may do what in which state, and exactly what each step changes.

The other tests play whole stories. Small faults planted in `rules.py` one at a time showed that a story can pass
although one of its rules is gone, because another rule happens to stop it. Here each rule stands alone.
"""
import pytest

from relay.rules import Refused, apply, apply_change, apply_delegation, apply_note, note_id

A, B, C = "a" * 40, "b" * 40, "c" * 40
WHO = {"owner": ("human", "owner"), "boss": ("X", "coordinator"), "ann": ("X", "author", "reviewer", "coordinator"), "ann2": ("X", "reviewer"),
       "bob": ("Y", "author", "reviewer"), "bot": ("Y", "reviewer"), "gate": ("relay", "gate")}
P = {"actors": {k: {"provider": v[0], "roles": list(v[1:]), "automatic": k == "bot"} for k, v in WHO.items()},
     "agent_paths": ["src/", "relay/"], "owner_paths": ["src/own/"], "max_corrections": 2, "delegation": {"max_hours": 24, "max_merges": 10, "paths": ["src/"]}}
STRICT = {**P, "owner_approves": True}
ASK = {"spec": "s", "paths": ["src/x.py"], "acceptance": "def test_x(): pass"}
M = "e" * 40
PASS = {"commit": A, "ok": True, "problems": [], "tests": 1, "output": "", "main": M}
YES = {"by": "bob", "provider": "Y", "commit": A, "verdict": "accept", "findings": []}
# A task that has been through everything, so that a field somebody forgets to clear shows up.
USED = {**ASK, "min_tests": 1, "max_corrections": 2, "needs_owner": False, "reserved": False, "delegation": None, "production": False, "attempt": 1, "corrections": 0,
        "revision": 1, "author": "ann", "run": "r1", "paused": {"why": "limit", "until": None}, "commit": A, "evidence": PASS, "review": YES, "approved": {"by": "owner", "commit": A},
        "merged": None, "tried": [A], "superseded": [C], "asked": {"commit": A, "id": 1, "at": "t"}, "slanted": "why", "by": {A: ["ann"]}, "seq": 7}
NEW = {"commit": B, "attempt": 1, "revision": 1}


def task(state, **more):
    return {**USED, "state": state, **more}


def steps(t, actor, op, policy=P, **args):
    """Only what the step changed."""
    before = dict(t)
    new = apply(policy, t, actor, op, args)
    assert t == before and new["seq"] == t["seq"] + 1
    return {k: v for k, v in new.items() if k != "seq" and (k not in t or t[k] != v)}


def refuses(t, actor, op, reason, policy=P, **args):
    with pytest.raises(Refused, match=reason):
        apply(policy, t, actor, op, args)


CLEAN = {"evidence": None, "review": None, "approved": None}
ACCEPT = {"commit": A, "revision": 1, "verdict": "accept"}
CHECK = {**PASS, "attempt": 1, "revision": 1}


def test_opening():
    t = apply(P, None, "boss", "open", ASK)
    later = ("tried", "superseded", "asked", "slanted", "by")
    fresh = {**USED, **CLEAN, "state": "open", "attempt": 0, "revision": 0, "author": None, "run": None, "paused": None, "commit": None, "seq": 1}
    assert t == {k: v for k, v in fresh.items() if k not in later}


@pytest.mark.parametrize("more, policy, needs, reserved", [
    ({}, P, False, False), ({"needs_owner": True}, P, True, True), ({}, STRICT, True, False), ({"paths": ["src/own/a.py"]}, P, True, False), ({"paths": ["src/"]}, P, True, False)])
def test_who_must_approve_is_set_when_a_task_opens(more, policy, needs, reserved):
    t = apply(policy, None, "owner", "open", {**ASK, **more})
    assert (t["needs_owner"], t["reserved"], t["production"]) == (needs, reserved, False)


@pytest.mark.parametrize("more, why", [
    ({"paths": []}, "relative"), ({"paths": ["/src/x"]}, "relative"), ({"paths": ["src/../x"]}, "relative"), ({"paths": [""]}, "relative"), ({"paths": [1]}, "relative"),
    ({"paths": ["other/x"]}, "agents may only"), ({"paths": ["src/x.py", "other/x"]}, "agents may only"), ({"paths": ["srcs/x"]}, "agents may only"), ({"paths": ["relay/rules.py"]}, "never be changed"),
    ({"acceptance": "x = 1"}, "at least one test"), ({"acceptance": "def helper(): pass"}, "at least one test"), ({"acceptance": "def test_("}, "do not parse"), ({"max_corrections": 3}, "at most 2"), ({"max_corrections": -1}, "at most 2"), ({"spec": None, "paths": None}, "relative")])
def test_what_a_task_may_not_be(more, why):
    refuses(None, "boss", "open", why, **{**ASK, **more})


def test_opening_and_names():
    refuses(task("open"), "boss", "open", "already exists", **ASK)
    refuses(None, "bob", "open", "not coordinator", **ASK)
    refuses(None, "nobody", "open", "not coordinator", **ASK)
    refuses(None, "ann", "claim", "no such task", run="r")
    refuses(task("open"), "ann", "explode", "unknown operation")
    refuses(task("open"), "ann", "claim", "malformed")
    assert apply(P, None, "boss", "open", {**ASK, "max_corrections": 0, "production": True})["production"]


@pytest.mark.parametrize("state, actor, op, args, changed", [
    ("open", "bob", "claim", {"run": "r2"}, {"state": "working", "author": "bob", "attempt": 2, "run": "r2", "paused": None, "asked": None, "slanted": None}),
    ("working", "ann", "resume", {"run": "r2"}, {"run": "r2", "paused": None}),
    ("failed", "ann", "resume", {"run": "r2"}, {"run": "r2", "paused": None}),
    ("working", "ann", "suspend", {"run": "r1", "why": "x" * 300, "until": "noon"}, {"paused": {"why": "x" * 200, "until": "noon"}}),
    ("failed", "ann", "suspend", {"run": "r1", "why": "x"}, {"paused": {"why": "x", "until": None}}),
    ("open", "boss", "revise", {"why": "w", "spec": "s2"}, {"spec": "s2", "revision": 2, "superseded": [C, A, A], "tried": [], "asked": None, "run": None, "commit": None, **CLEAN}),
    ("reviewed", "boss", "revise", {"why": "w", "acceptance": "def test_a(): pass\ndef test_b(): pass"},
     {"state": "working", "acceptance": "def test_a(): pass\ndef test_b(): pass", "min_tests": 2, "revision": 2, "superseded": [C, A, A], "tried": [], "asked": None, "run": None, "commit": None, **CLEAN}),
    ("reviewed", "owner", "revise", {"why": "w", "paths": ["src/own/x"]},
     {"state": "working", "paths": ["src/own/x"], "needs_owner": True, "revision": 2, "superseded": [C, A, A], "tried": [], "asked": None, "run": None, "commit": None, **CLEAN}),
    ("working", "ann", "submit", {"run": "r1", "commit": B}, {"state": "checking", "commit": B, "tried": [A, B], "by": {A: ["ann"], B: ["ann"]}, "paused": None, **CLEAN}),
    ("working", "ann", "submit", {"run": "r1", "commit": A}, {"state": "checking", "tried": [A, A], "paused": None, **CLEAN}),
    ("checked", "ann", "submit", {"run": "r1", "commit": B}, {"state": "checking", "commit": B, "tried": [A, B], "by": {A: ["ann"], B: ["ann"]}, "paused": None, **CLEAN}),
    ("reviewed", "ann", "submit", {"run": "r1", "commit": B}, {"state": "checking", "commit": B, "tried": [A, B], "by": {A: ["ann"], B: ["ann"]}, "paused": None, **CLEAN}),
    ("checking", "gate", "checked", {**CHECK, "tests": 5}, {"state": "checked", "evidence": {**PASS, "tests": 5}}),
    ("checking", "gate", "checked", {**CHECK, "ok": False}, {"state": "failed", "corrections": 1, "evidence": {**PASS, "ok": False}}),
    ("checked", "gate", "asked", {"commit": A, "id": 2, "at": "u"}, {"asked": {"commit": A, "id": 2, "at": "u"}}),
    ("checked", "gate", "asked", {"slanted": "y" * 400}, {"slanted": "y" * 300}),
    ("reviewed", "gate", "asked", {"slanted": "y"}, {"slanted": "y"}),
    ("checked", "bob", "review", {**ACCEPT, "findings": ["f"]}, {"state": "reviewed", "review": {**YES, "findings": ["f"]}}),
    ("checked", "bob", "review", {**ACCEPT, "verdict": "reject", "findings": ["f"]}, {"state": "failed", "corrections": 1, "review": {**YES, "verdict": "reject", "findings": ["f"]},
     "evidence": {"commit": A, "ok": False, "problems": ["rejected in review", "f"], "tests": 0, "output": ""}}),
    ("reviewed", "gate", "merge", {}, {"state": "merging"}),
    ("merging", "gate", "merged", {"commit": A}, {"state": "merged", "merged": A}),
    ("merging", "gate", "outdated", {}, {"state": "working", **CLEAN}),
    ("working", "boss", "takeover", {"why": "w"}, {"state": "open", "author": None, "run": None, "paused": None, "commit": None, **CLEAN}),
    ("reviewed", "owner", "takeover", {"why": "w"}, {"state": "open", "author": None, "run": None, "paused": None, "commit": None, **CLEAN}),
    ("reviewed", "boss", "cancel", {}, {"state": "cancelled"}), ("open", "owner", "cancel", {}, {"state": "cancelled"}), ("escalated", "boss", "cancel", {}, {"state": "cancelled"})])
def test_exactly_what_a_step_changes(state, actor, op, args, changed):
    assert steps(task(state), actor, op, **args) == changed


def test_steps_that_depend_on_more_than_the_state():
    assert steps(task("reviewed", approved=None), "owner", "approve", commit=A) == {"approved": {"by": "owner", "commit": A}}
    assert steps(task("escalated", corrections=3), "owner", "takeover", why="w")["corrections"] == 0
    assert "corrections" not in steps(task("failed", corrections=1), "boss", "takeover", why="w")
    # The first failure after the limit goes to the owner, not the one at the limit.
    assert steps(task("checking", corrections=1), "gate", "checked", **{**CHECK, "ok": False})["state"] == "failed"
    assert steps(task("checking", corrections=2), "gate", "checked", **{**CHECK, "ok": False})["state"] == "escalated"
    # A slanted request takes back an automatic acceptance, and only that.
    assert steps(task("reviewed", review={**YES, "by": "bot"}), "gate", "asked", slanted="y") == {"state": "checked", "slanted": "y", "review": None, "approved": None}
    assert steps(task("merging", delegation="d"), "gate", "outdated")["delegation"] is None
    # The owner's mark survives a revision that doesn't touch the owner's paths.
    assert "needs_owner" not in steps(task("checked", needs_owner=True), "boss", "revise", why="w", spec="z")
    assert steps(task("checked", commit=None, tried=[]), "boss", "revise", why="w", spec="z")["revision"] == 2
    assert steps(task("checked"), "bob", "review", STRICT, **ACCEPT)["needs_owner"] is True


@pytest.mark.parametrize("op, allowed, actor, args", [
    ("claim", {"open"}, "bob", {"run": "r"}), ("resume", {"working", "failed"}, "ann", {"run": "r"}), ("suspend", {"working", "failed"}, "ann", {"run": "r1", "why": "w"}),
    ("revise", {"open", "working", "failed", "checking", "checked", "reviewed"}, "owner", {"why": "w", "spec": "z"}),
    ("submit", {"working", "failed", "checked", "reviewed"}, "ann", {"run": "r1", "commit": B}), ("checked", {"checking"}, "gate", CHECK),
    ("asked", {"checked"}, "gate", {"commit": A, "id": 1, "at": "t"}), ("review", {"checked"}, "bob", ACCEPT), ("approve", {"reviewed"}, "owner", {"commit": A}),
    ("asked", {"working", "failed", "checking", "checked", "reviewed", "escalated", "merging"}, "gate", {"slanted": "y"}),
    ("merge", {"reviewed"}, "gate", {}), ("merged", {"merging"}, "gate", {"commit": A}), ("outdated", {"merging"}, "gate", {}),
    ("takeover", {"working", "failed", "checking", "checked", "reviewed", "escalated"}, "owner", {"why": "w"}),
    ("cancel", {"open", "working", "failed", "checking", "checked", "reviewed", "escalated"}, "owner", {})])
def test_in_which_states_a_step_is_possible(op, allowed, actor, args):
    done = set()
    for state in ("open", "working", "failed", "checking", "checked", "reviewed", "escalated", "merging", "merged", "cancelled"):
        try:
            apply(P, task(state), actor, op, args)
            done.add(state)
        except Refused:
            pass
    assert done == allowed


@pytest.mark.parametrize("op, state, allowed, args", [
    ("claim", "open", {"ann", "bob"}, {"run": "r"}), ("resume", "working", {"ann"}, {"run": "r"}), ("suspend", "working", {"ann"}, {"run": "r1", "why": "w"}),
    ("revise", "working", {"owner", "boss", "ann"}, {"why": "w", "spec": "z"}), ("submit", "working", {"ann"}, {"run": "r1", "commit": B}), ("checked", "checking", {"gate"}, CHECK),
    ("asked", "checked", {"gate"}, {"slanted": "y"}), ("review", "checked", {"bob"}, ACCEPT), ("approve", "reviewed", {"owner"}, {"commit": A}), ("merge", "reviewed", {"gate"}, {}),
    ("merged", "merging", {"gate"}, {"commit": A}), ("outdated", "merging", {"gate"}, {}), ("takeover", "working", {"owner", "boss", "ann"}, {"why": "w"}),
    ("takeover", "escalated", {"owner"}, {"why": "w"}), ("cancel", "working", {"owner", "boss", "ann"}, {})])
def test_who_may_take_a_step(op, state, allowed, args):
    def can(who, **more):
        try:
            return bool(apply(P, task(state, **more), who, op, args))
        except Refused:
            return False
    everyone = [*WHO, "stranger"]
    assert {w for w in everyone if can(w)} == allowed
    if op in ("revise", "takeover", "cancel"):      # production work is the owner's alone
        assert {w for w in everyone if can(w, production=True)} == {"owner"}


@pytest.mark.parametrize("state, actor, op, args, why", [
    ("working", "ann", "suspend", {"run": "old", "why": "w"}, "current run"), ("working", "ann", "submit", {"run": "old", "commit": B}, "not the current run"),
    ("working", "ann", "submit", {"run": "r1", "commit": "abc"}, "full commit"), ("failed", "ann", "submit", {"run": "r1", "commit": A}, "already failed"),
    ("checked", "ann", "submit", {"run": "r1", "commit": A}, "already submitted"), ("reviewed", "ann", "submit", {"run": "r1", "commit": A}, "already submitted"),
    ("working", "boss", "revise", {"spec": "z"}, "say why"), ("working", "boss", "revise", {"why": "w"}, "give a new"), ("working", "boss", "takeover", {}, "say why"),
    ("working", "boss", "revise", {"why": "w", "paths": ["src/y.py"]}, "only the owner can let"), ("working", "owner", "revise", {"why": "w", "paths": ["other/y"]}, "agents may only"),
    ("checking", "gate", "checked", {**CHECK, "commit": B}, "no longer being checked"), ("checking", "gate", "checked", {**CHECK, "attempt": 2}, "no longer being checked"),
    ("checking", "gate", "checked", {**CHECK, "revision": 0}, "no longer being checked"),
    ("checked", "gate", "asked", {"commit": B, "id": 1, "at": "t"}, "once this commit"), ("checked", "bob", "review", {**ACCEPT, "commit": B}, "different commit"),
    ("checked", "bob", "review", {**ACCEPT, "revision": 0}, "earlier scope"), ("checked", "bob", "review", {"commit": A, "verdict": "accept"}, "earlier scope"),
    ("checked", "bob", "review", {**ACCEPT, "verdict": "maybe"}, "accept or reject"), ("checked", "ann2", "review", ACCEPT, "different provider"),
    ("reviewed", "owner", "approve", {"commit": B}, "different commit"), ("merging", "gate", "merged", {"commit": B}, "not merging this")])
def test_what_is_refused_for_another_reason(state, actor, op, args, why):
    refuses(task(state), actor, op, why, **args)


def test_nobody_reviews_what_they_handed_in_before_a_takeover():
    """Bob took over from Ann and handed in her commit unchanged."""
    t = task("checked", author="bob", by={A: ["ann", "bob"]})
    for who in ("ann", "ann2", "bob", "bot"):
        refuses(t, who, "review", "own work|different provider", **ACCEPT)
    assert steps(task("checked", author="bob", by={A: ["bob"], B: ["ann"]}), "ann", "review", **ACCEPT)["state"] == "reviewed"      # his own commit
    del (old := task("checked"))["by"]          # from before this was written down
    assert steps(old, "bob", "review", **ACCEPT)["state"] == "reviewed" and steps({**old, "state": "working"}, "ann", "submit", run="r1", commit=A)["by"] == {A: ["ann"]}
    assert steps(task("working", author="bob"), "bob", "submit", run="r1", commit=A)["by"] == {A: ["ann", "bob"]}


def test_reviews():
    same = {**P, "cross_provider_review": False}
    refuses(task("checked"), "ann", "review", "own work", same, **ACCEPT)
    assert steps(task("checked"), "ann2", "review", same, **ACCEPT)["state"] == "reviewed"
    refuses(task("checked", superseded=[A]), "gate", "asked", "old scope", commit=A, id=1, at="t")
    fine = task("checked", slanted=None)
    assert steps(fine, "bot", "review", **ACCEPT) == {"state": "reviewed", "needs_owner": True, "review": {**YES, "by": "bot"}}
    refuses({**fine, "slanted": "y"}, "bot", "review", "can't be accepted by an automatic", **ACCEPT)
    for asked in (None, {"commit": B, "id": 1, "at": "t"}):
        refuses({**fine, "asked": asked}, "bot", "review", "no plain review request", **ACCEPT)
    assert steps(task("checked", asked=None), "bot", "review", **{**ACCEPT, "verdict": "reject"})["state"] == "failed"


# -- merging without the owner --------------------------------------------------------------------------
NOW = "2026-01-01T12:00:00+00:00"
D = {"hours": 2, "merges": 1, "paths": ["src/"], "automatic_review": True, "by": "owner", "at": "2026-01-01T11:00:00+00:00", "until": "2026-01-01T13:00:00+00:00", "ended": None, "seq": 1}


def merges(t, d=D, policy=STRICT, now=NOW, tasks=None):
    try:
        new = apply(policy, t, "gate", "merge", {"now": now, "delegations": {"d": d} if d else {}, "tasks": tasks or {}})
    except Refused as e:
        assert "waiting for the owner" in str(e)
        return False
    assert new["state"] == "merging"
    return new["delegation"] or True


def test_when_a_merge_waits_for_the_owner():
    t = task("reviewed", approved=None)
    assert merges(t, None, P) is True and not merges(t, None) and not merges({**t, "needs_owner": True}, None, P)
    assert merges(task("reviewed"), None) is True                                     # approved, for this commit
    assert not merges(task("reviewed", approved={"by": "owner", "commit": B}), None)
    assert merges(t) == "d"


@pytest.mark.parametrize("change", [
    {"reserved": True}, {"production": True}, {"paths": ["src/own/x"]}, {"paths": ["relay/x"]}, {"paths": ["src/x", "relay/x"]}, {"review": {**YES, "commit": B}},
    {"review": {**YES, "by": "ann2"}}, {"review": {**YES, "by": "gone"}}])
def test_what_no_delegation_covers(change):
    assert not merges(task("reviewed", approved=None, **change))


def test_a_task_from_before_the_feature_is_not_covered():
    t = task("reviewed", approved=None)
    del t["reserved"]
    assert not merges(t)


def test_the_limits_of_a_delegation():
    t = task("reviewed", approved=None)
    assert not merges(t, {**D, "ended": {"by": "boss", "at": NOW}}) and not merges(t, policy={k: v for k, v in STRICT.items() if k != "delegation"})
    assert merges(t, now=D["at"]) == "d" and not merges(t, now="2026-01-01T10:59:59+00:00")
    assert merges(t, now="2026-01-01T12:59:59+00:00") == "d" and not merges(t, now=D["until"])
    assert not merges(t, tasks={"other": {"delegation": "d"}}) and merges(t, tasks={"other": {"delegation": "e"}, "old": {}}) == "d"
    assert merges(t, {**D, "merges": 2}, tasks={"other": {"delegation": "d"}}) == "d"
    assert not merges(t, policy={**STRICT, "delegation": {**P["delegation"], "paths": ["docs/"]}})          # the policy has become narrower since
    assert not merges(t, {**D, "merges": 5}, {**STRICT, "delegation": {**P["delegation"], "max_merges": 1}}, tasks={"other": {"delegation": "d"}})
    bot = {**t, "review": {**YES, "by": "bot"}}
    assert merges(bot) == "d" and not merges(bot, {**D, "automatic_review": False}) and merges(t, {**D, "automatic_review": False}) == "d"


TERMS = {"hours": 2, "merges": 1, "paths": ["src/"], "automatic_review": True, "at": D["at"], "now": NOW}


def test_starting_and_ending_a_delegation():
    assert apply_delegation(P, None, "owner", "delegate", TERMS) == D
    for hours, merges_ in ((1, 1), (24, 10)):
        assert apply_delegation(P, None, "owner", "delegate", {**TERMS, "hours": hours, "merges": merges_, "now": D["at"]})
    early = apply_delegation(P, None, "owner", "revoke", {"now": NOW})          # it overtook the delegation
    assert early == {"ended": {"by": "owner", "at": NOW}, "seq": 1}
    with pytest.raises(Refused, match="used before"):
        apply_delegation(P, early, "owner", "delegate", TERMS)
    assert apply_delegation(P, D, "boss", "revoke", {"now": NOW}) == {**D, "ended": {"by": "boss", "at": NOW}, "seq": 2}


@pytest.mark.parametrize("more, why", [
    ({"hours": 0}, "hours is"), ({"hours": 25}, "hours is"), ({"hours": True}, "hours is"), ({"merges": 0}, "merges is"), ({"merges": 11}, "merges is"), ({"merges": 1.0}, "merges is"),
    ({"automatic_review": 1}, "true or false"), ({"paths": "src/"}, "a list"), ({"paths": ["relay/"]}, "never be changed"), ({"paths": []}, "relative"), ({"paths": ["src/", "lib/"]}, "only .* can be delegated"),
    ({"extra": 1}, "exactly"), ({"now": D["until"]}, "already run out")])
def test_terms_the_owner_cannot_give(more, why):
    with pytest.raises(Refused, match=why):
        apply_delegation({**P, "agent_paths": ["src/", "relay/", "lib/"]}, None, "owner", "delegate", {**TERMS, **more})


@pytest.mark.parametrize("d, actor, op, args, why", [
    (None, "boss", "delegate", TERMS, "not owner"), (D, "owner", "delegate", TERMS, "used before"), (D, "owner", "extend", {"now": NOW}, "unknown operation"),
    (D, "bob", "revoke", {"now": NOW}, "not owner or coordinator"), ({**D, "ended": {"by": "x"}}, "owner", "revoke", {"now": NOW}, "already ended"),
    (None, "owner", "delegate", {k: v for k, v in TERMS.items() if k != "hours"}, "exactly"), (None, "owner", "delegate", {**TERMS, "at": "soon"}, "malformed")])
def test_other_refusals_around_delegations(d, actor, op, args, why):
    with pytest.raises(Refused, match=why):
        apply_delegation(P, d, actor, op, args)


def test_no_delegation_without_a_policy_for_it():
    with pytest.raises(Refused, match="does not allow"):
        apply_delegation({"actors": P["actors"]}, None, "owner", "delegate", TERMS)


def test_adopting():
    assert apply_change(P, None, "owner", "adopt", {"commit": A}) == {"state": "approved", "commit": A, "by": "owner", "seq": 1}
    assert apply_change(P, {"seq": 4}, "owner", "adopt", {"commit": A})["seq"] == 5
    for actor, args in (("boss", {"commit": A}), ("owner", {"commit": A[:7]}), ("owner", {})):
        with pytest.raises(Refused):
            apply_change(P, None, actor, "adopt", args)


# -- notes ----------------------------------------------------------------------------------------------
def test_notes():
    say = lambda n, who, op="note", **a: apply_note(P, n, who, op, a)  # noqa: E731
    n = say(None, "boss", kind="decision", text="x")
    assert n == {"kind": "decision", "text": "x", "by": "boss", "confirmed_by": None, "settled": None, "seq": 1}
    assert say(n, "bob", kind="fact", text="y" * 2000)["seq"] == 2 and say(None, "owner", kind="decision", text="x")["confirmed_by"] == "owner"
    sure = say(n, "owner", "confirm", commit=note_id(n))
    assert sure == {**n, "confirmed_by": "owner", "seq": 2} and say(sure, "owner", kind="decision", text="z")["text"] == "z"
    assert say(n, "boss", "settle", answer="a" * 3000) == {**n, "settled": {"by": "boss", "answer": "a" * 2000}, "seq": 2} and say(sure, "owner", "settle", answer="a")["settled"]
    for old, who, op, args, why in [
            (None, "gate", "note", {"kind": "fact", "text": "x"}, "is not"), (None, "boss", "note", {"kind": "rumour", "text": "x"}, "kind is"), (None, "boss", "note", {"kind": "fact", "text": ""}, "1 to 2000"),
            (None, "boss", "note", {"kind": "fact", "text": "x" * 2001}, "1 to 2000"), (None, "boss", "note", {"kind": "fact", "text": 5}, "1 to 2000"), (None, "bob", "note", {"kind": "decision", "text": "x"}, "only a coordinator"),
            (sure, "boss", "note", {"kind": "decision", "text": "x"}, "under a new name"), (None, "owner", "confirm", {"commit": A}, "no such"), (n, "boss", "confirm", {"commit": note_id(n)}, "not owner"),
            (n, "owner", "confirm", {"commit": A}, "has changed"), (n, "bob", "settle", {"answer": "a"}, "only a coordinator"), (sure, "boss", "settle", {"answer": "a"}, "only the owner"),
            (n, "boss", "settle", {}, "say how"), (n, "boss", "sing", {}, "unknown operation"), (None, "boss", "note", {"text": "x"}, "malformed")]:
        with pytest.raises(Refused, match=why):
            apply_note(P, old, who, op, args)
