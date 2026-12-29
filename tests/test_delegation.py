"""Work that merges while the owner is away, how that ends, and how the owner changes main directly."""
import json
import time

import pytest
from test_gate import GOOD, lab, sh  # noqa: F401
from test_github import comment

from relay import gate as gate_module
from relay import github
from relay.gate import LEDGER, Gate

TERMS = {"hours": 8, "merges": 2, "paths": ["src/"], "automatic_review": False}
LIMITS = {"max_hours": 24, "max_merges": 10, "paths": ["src/", "docs/"]}
HOUR = 3600


def at(seconds=0):
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + seconds))


@pytest.fixture
def away(lab):  # noqa: F811
    lab.set_policy(delegation=LIMITS, owner_approves=True)
    return lab


def later(monkeypatch, seconds):
    monkeypatch.setattr(gate_module, "clock", lambda: at(seconds))


def finish(lab, name="T", files=GOOD, reviewer="codex", **more):  # noqa: F811
    _, c, t = lab.deliver(files, name=name, **more)
    assert t["state"] == "checked", t["evidence"]
    lab.gate.do(reviewer, "review", name, commit=c, verdict="accept")
    return c, lab.gate.advance(name)


def page(lab):  # noqa: F811
    return lab.gate.git("show", f"{lab.gate.fetch(LEDGER)}:STATE.md")


def show(lab, path):  # noqa: F811
    return sh("git", "--git-dir", lab.origin, "show", f"main:{path}")


def test_every_merge_waits_for_the_owner_even_if_an_agent_leaves_the_flag_out(away):
    before = away.main()
    _, t = finish(away)
    assert t["state"] == "reviewed" and away.main() == before


def test_without_that_setting_two_agents_can_merge_alone(lab):  # noqa: F811
    assert finish(lab)[1]["state"] == "merged"


def test_a_delegated_merge_is_never_recorded_as_the_owners_approval(away):
    away.gate.do("owner", "delegate", "night", **TERMS)
    assert "0 of 2 merges used" in page(away)
    c, t = finish(away)
    assert t["state"] == "merged" and away.main() == c
    assert t["approved"] is None and t["delegation"] == "night"
    assert [e["delegation"] for e in away.gate.history() if e["op"] == "merge"] == ["night"]
    assert "The owner has not approved it" in page(away) and "1 of 2 merges used" in page(away)


def test_only_the_owner_delegates_and_only_within_the_policy(away):
    d = lambda who="owner", match=None, **k: away.refused(who, "delegate", "night", match=match, **{**TERMS, **k})  # noqa: E731
    d("claude", match="not owner")
    d(hours=25, match="1 to 24")
    d(hours=0, match="1 to 24")
    d(hours=True, match="1 to 24")
    d(merges=11, match="1 to 10")
    d(automatic_review="no", match="true or false")
    d(paths=["tests/"], match="can be delegated")
    d(paths=["relay/"], match="only change")
    d(paths=["src/../relay/"], match="relative")
    d(paths="src/", match="list")
    d(paths=[], match="relative")
    d(extra=1, match="exactly")
    away.refused("owner", "delegate", "night", hours=8, match="exactly")
    away.refused("codex", "revoke", "night", match="no such")
    away.gate.do("owner", "delegate", "night", **TERMS)
    d(match="used before")


def test_a_policy_without_delegation_allows_none(lab):  # noqa: F811
    lab.refused("owner", "delegate", "night", **TERMS, match="does not allow")


def test_it_ends_by_itself(away, monkeypatch):
    away.gate.do("owner", "delegate", "night", **TERMS)
    later(monkeypatch, 8 * HOUR + 60)
    _, t = finish(away)
    assert t["state"] == "reviewed" and t["delegation"] is None and "Nothing. Every merge that needs the owner" in page(away)


def test_the_time_runs_from_when_the_owner_wrote_it(away):
    away.gate.do("owner", "delegate", "night", **{**TERMS, "hours": 2}, at=at(-HOUR))
    d = away.gate.all("delegations", away.gate.fetch(LEDGER))["night"]
    assert d["until"] <= at(HOUR + 5)
    away.refused("owner", "delegate", "old", **TERMS, at=at(-9 * HOUR), match="run out")


def test_any_coordinator_can_stop_it_and_nobody_can_restart_it(away):
    away.gate.do("owner", "delegate", "night", **TERMS)
    away.refused("antigravity", "revoke", "night", match="not owner or coordinator")
    away.gate.do("codex", "revoke", "night")
    away.refused("owner", "delegate", "night", **TERMS, match="used before")
    assert finish(away)[1]["state"] == "reviewed"


def test_the_policy_can_end_every_delegation_at_once(away):
    away.gate.do("owner", "delegate", "night", **TERMS)
    away.set_policy(delegation=None)
    assert finish(away)[1]["state"] == "reviewed"


@pytest.mark.parametrize("more", [{"needs_owner": True}, {"production": True}, {"paths": ["src/"]}, {"paths": ["src/value.py", "docs/x.md"]}])
def test_what_a_delegation_never_covers(away, more):
    """Reserved for the owner, production, paths holding the owner's files, and anything partly outside."""
    away.gate.do("owner", "delegate", "night", **TERMS)
    assert finish(away, **more)[1]["state"] == "reviewed"


def test_tasks_from_before_this_feature_still_wait(away):
    c, _ = finish(away)
    t = {k: v for k, v in away.gate.task("T").items() if k != "reserved"}
    from relay import rules
    assert rules.delegated(away.gate.policy(), t, {"night": {**TERMS, "at": at(-5), "until": at(HOUR), "ended": None}}, {}, at()) is None
    assert rules.delegated(away.gate.policy(), {**t, "reserved": False}, {"night": {**TERMS, "at": at(-5), "until": at(HOUR), "ended": None}}, {}, at()) == "night"


def test_review_by_the_same_provider_is_not_enough_even_where_the_policy_allows_it(away):
    away.set_policy(cross_provider_review=False, actors={"claude2": {"roles": ["reviewer"], "provider": "anthropic"}})
    away.gate.do("owner", "delegate", "night", **TERMS)
    assert finish(away, reviewer="claude2")[1]["state"] == "reviewed"


@pytest.mark.parametrize("allowed", [False, True])
def test_an_automatic_review_counts_only_if_the_owner_said_so(away, allowed):
    away.set_policy(actors={"bot": {"roles": ["reviewer"], "provider": "openai", "automatic": True}})
    away.gate.do("owner", "delegate", "night", **{**TERMS, "automatic_review": allowed})
    _, c, _ = away.deliver()
    away.gate.record("T", away.gate.me, "asked", {"commit": c, "id": 1, "at": at()})
    away.gate.do("bot", "review", "T", commit=c, verdict="accept")
    assert away.gate.advance("T")["state"] == ("merged" if allowed else "reviewed")


def two(lab):  # noqa: F811
    finish(lab, "A", {"src/a.py": "a = 1\n", **GOOD}, paths=["src/a.py", "src/value.py"])
    finish(lab, "B", {"src/b.py": "b = 1\n"}, paths=["src/b.py"])


def test_the_number_of_merges_is_a_limit(away):
    away.gate.do("owner", "delegate", "night", **{**TERMS, "merges": 1})
    two(away)
    assert [away.gate.task(x)["state"] for x in "AB"] == ["merged", "reviewed"]


def accounts(lab):  # noqa: F811
    p = json.loads((lab.tmp / "seed/relay/policy.json").read_text())["actors"]
    lab.set_policy(actors={"human": p["owner"], "human via claude": p["claude"], "codex": p["codex"]})
    return lambda text, app=None, **k: github.handle(lab.gate, comment("human", text, app), **k)


def test_one_comment_starts_it(away):
    say = accounts(away)
    text = "/relay delegate night\n" + json.dumps(TERMS)
    assert "not owner" in say(text, "claude")["refused"]
    out = say(text)
    assert out["ok"] and out["state"].startswith("delegated until") and out["result"]["merges"] == 2
    two(away)
    assert [away.gate.task(x)["state"] for x in "AB"] == ["merged", "merged"]
    assert say("/relay revoke night", "claude")["state"] == "ended"


def test_rerunning_an_old_delegation_starts_nothing(away):
    """It may have failed the first time, and the owner may have changed their mind since."""
    assert "rerun" in accounts(away)("/relay delegate night\n" + json.dumps(TERMS), rerun=True)["refused"]


def test_the_comment_cannot_set_its_own_clock(away):
    say = accounts(away)
    assert say("/relay delegate night\n" + json.dumps({**TERMS, "at": at(9 * HOUR), "now": at(9 * HOUR)}))["ok"]
    assert away.gate.all("delegations", away.gate.fetch(LEDGER))["night"]["until"] < at(8 * HOUR + 60)


def pull(lab, files, n=7):  # noqa: F811
    c = lab.push({"branch": "gate-change"}, files)
    sh("git", "--git-dir", lab.origin, "update-ref", f"refs/pull/{n}/head", c)
    return c


def test_the_owner_puts_an_exact_commit_on_main_without_unlocking_it(away):
    say = accounts(away)
    old = pull(away, {"relay/x.py": "x = 1\n"})
    c = pull(away, {"relay/x.py": "x = 2\n"})
    before = away.main()
    assert "not owner" in say(f"/relay adopt 7 {c}", "claude")["refused"]
    assert "all 40" in say(f"/relay adopt 7 {c[:7]}")["refused"]
    assert "all 40" in say("/relay adopt 7")["refused"]
    assert "latest commit" in say(f"/relay adopt 7 {old}")["refused"]
    assert "latest commit" in say(f"/relay adopt 8 {c}")["refused"]
    assert "rerun" in say(f"/relay adopt 7 {c}", rerun=True)["refused"]
    assert away.main() == before
    assert say(f"/relay adopt 7 {c}")["state"] == "on main" and away.main() == c
    assert "already" in say(f"/relay adopt 7 {c}")["refused"]
    assert [(e["op"], e["name"], e["actor"]) for e in away.gate.history()] == [("adopt", "7", "human")]


def test_adopting_is_refused_once_main_has_moved(away):
    say = accounts(away)
    c = pull(away, {"relay/x.py": "x = 1\n"})
    away.set_policy(max_corrections=1)
    assert "main has moved" in say(f"/relay adopt 7 {c}")["refused"]


def test_a_task_opened_before_the_setting_waits_for_the_owner_too(lab):  # noqa: F811
    lab.open()
    lab.set_policy(owner_approves=True)
    a = lab.gate.do("claude", "claim", "T")
    c = lab.push(a, GOOD)
    lab.gate.do("claude", "submit", "T", run=a["run"])
    lab.gate.advance("T")
    lab.gate.do("codex", "review", "T", commit=c, verdict="accept")
    assert lab.gate.advance("T")["state"] == "reviewed" and "/relay approve T" in page(lab)


def stop_at_main(monkeypatch, pushed):
    """The gate dies just before or just after it pushes main."""
    real = Gate.push

    def push(self, commit, ref, expect):
        if ref != gate_module.MAIN:
            return real(self, commit, ref, expect)
        if pushed:
            real(self, commit, ref, expect)
        raise KeyboardInterrupt
    monkeypatch.setattr(Gate, "push", push)


@pytest.mark.parametrize("pushed", [False, True])
def test_a_merge_decided_in_time_is_finished_even_if_the_delegation_ends(away, monkeypatch, pushed):
    """Taking the decision back could not stop a push that is on its way, and the ledger would then deny it."""
    away.gate.do("owner", "delegate", "night", **TERMS)
    stop_at_main(monkeypatch, pushed)
    with pytest.raises(KeyboardInterrupt):
        finish(away)
    monkeypatch.undo()
    away.gate.do("claude", "revoke", "night")
    t = away.new_gate().advance("T")
    assert t["state"] == "merged" and t["delegation"] == "night" and away.main() == t["commit"]


@pytest.mark.parametrize("pushed", [False, True])
def test_an_interrupted_adoption_is_on_record(away, monkeypatch, pushed):
    say = accounts(away)
    p = json.loads((away.tmp / "seed/relay/policy.json").read_text())
    c = pull(away, {"relay/policy.json": json.dumps({**p, "actors": {}})})       # even one that takes the owner's role away
    stop_at_main(monkeypatch, pushed)
    with pytest.raises(KeyboardInterrupt):
        say(f"/relay adopt 7 {c}")
    monkeypatch.undo()
    assert away.gate.history()[-1]["commit"] == c
    if not pushed:
        assert say(f"/relay adopt 7 {c}")["state"] == "on main"
    assert away.main() == c


def test_the_owner_takes_a_delegated_merge_back_by_adopting_a_revert(away):
    say, first = accounts(away), away.main()
    say("/relay delegate night\n" + json.dumps(TERMS))
    finish(away)
    c = pull(away, {"src/value.py": None})
    assert say(f"/relay adopt 7 {c}")["state"] == "on main"
    assert sh("git", "--git-dir", away.origin, "diff", first, "main") == ""


def test_a_branch_cannot_pose_as_main_or_the_ledger(away):
    """git also lists refs that merely end in the name asked for, and sorts this one first."""
    p = json.loads((away.tmp / "seed/relay/policy.json").read_text())
    p["actors"]["claude"]["roles"].append("owner")
    c = away.push({"branch": "a/refs/heads/main"}, {"relay/policy.json": json.dumps(p)})
    away.gate.git("fetch", "-q", away.origin, c)
    finish(away)
    away.refused("claude", "approve", "T", commit=away.gate.task("T")["commit"], match="not owner")


def test_deleting_the_branch_during_a_merge_does_not_hide_the_merge(away, monkeypatch):
    """A second gate that can't get the commit must not conclude that the change no longer fits."""
    away.gate.do("owner", "delegate", "night", **{**TERMS, "merges": 1})
    real, second = Gate.push, []

    def push(self, commit, ref, expect):
        if ref == gate_module.MAIN and not second:
            sh("git", "--git-dir", away.origin, "update-ref", "-d", "refs/heads/relay/T/a1")
            second.append(away.new_gate())
            with pytest.raises(RuntimeError, match="cannot compare"):
                second[0].advance("T")
        return real(self, commit, ref, expect)
    monkeypatch.setattr(Gate, "push", push)
    c, t = finish(away)
    assert second and t["state"] == "merged" and away.main() == c and "1 of 1 merges used" in page(away)


def test_adopting_while_main_moves_says_that_nothing_changed(away, monkeypatch):
    say, real = accounts(away), Gate.push
    c = pull(away, {"relay/x.py": "x = 1\n"})

    def push(self, commit, ref, expect):
        if ref == gate_module.MAIN:
            monkeypatch.undo()
            away.set_policy(max_corrections=1)
        return real(self, commit, ref, expect)
    monkeypatch.setattr(Gate, "push", push)
    assert "nothing was changed" in say(f"/relay adopt 7 {c}")["refused"]
    assert away.gate.all("changes", away.gate.fetch(LEDGER))["7"]["state"] == "approved"


def test_a_repeated_delivery_of_a_delegation_answers_with_its_terms(away):
    accounts(away)
    first = comment("human", "/relay delegate night\n" + json.dumps(TERMS))
    assert github.handle(away.gate, first)["ok"]
    assert github.handle(away.gate, first, rerun=True)["state"].startswith("delegated until")
