"""Failures seen in other multi-worker systems: events delivered twice, stale summaries, scope that
changes under a worker, lost answers and unreachable services."""
import json
import os
import time

import pytest
from test_gate import GOOD, TASK, lab, sh  # noqa: F401
from test_github import comment, set_accounts

from relay import github
from relay.gate import LEDGER
from relay.rules import Refused

NARROW = {"spec": "Only value(), no docs", "paths": ["src/value.py"], "why": "owner narrowed it by phone"}


def page(lab):  # noqa: F811
    return lab.gate.git("show", f"{lab.gate.fetch(LEDGER)}:STATE.md")


# -- one event, delivered twice ----------------------------------------------------------------------
def test_a_redelivered_takeover_does_not_evict_the_new_holder(lab):  # noqa: F811
    lab.open()
    lab.gate.do("claude", "claim", "T")
    lab.gate.do("codex", "takeover", "T", why="limit", request="c1")
    lab.gate.do("antigravity", "claim", "T")
    lab.refused("codex", "takeover", "T", why="limit", request="c1", match="already handled")
    assert lab.gate.task("T")["author"] == "antigravity"


def test_a_redelivered_note_does_not_bring_back_old_words(lab):  # noqa: F811
    lab.gate.do("owner", "note", "goal", kind="decision", text="Plan A", request="c1")
    lab.gate.do("owner", "note", "goal", kind="decision", text="Plan B", request="c2")
    lab.refused("owner", "note", "goal", kind="decision", text="Plan A", request="c1", match="already handled")
    assert lab.gate.notes()["goal"]["text"] == "Plan B"


def test_redelivery_after_a_lost_answer_gives_the_same_answer(lab):  # noqa: F811
    """The gate recorded a claim but the reply never arrived. The same comment is processed again."""
    set_accounts(lab)
    github.handle(lab.gate, comment("human", "/relay open T\n" + json.dumps(TASK), n=1))
    first, again = (github.handle(lab.gate, comment("human", "/relay claim T", "claude", n=2)) for _ in range(2))
    assert first["ok"] and again["ok"] and again["result"]["run"] == first["result"]["run"]
    assert [e["op"] for e in lab.gate.history()] == ["open", "claim"]


def test_gate_that_died_after_recording_finishes_on_redelivery(lab):  # noqa: F811
    set_accounts(lab)
    github.handle(lab.gate, comment("human", "/relay open T\n" + json.dumps(TASK), n=1))
    a = github.handle(lab.gate, comment("human", "/relay claim T", "claude", n=2))["result"]
    c = lab.push(a, GOOD)
    lab.gate.do("human via claude", "submit", "T", run=a["run"], commit=c, request="3")    # died before checking
    out = github.handle(lab.gate, comment("human", "/relay submit T\n" + json.dumps({"run": a["run"]}), "claude", n=3))
    assert out["ok"] and out["state"] == "checked"


def test_one_approval_releases_one_commit_of_one_task(lab):  # noqa: F811
    _, c, _ = lab.deliver(needs_owner=True)
    lab.gate.do("codex", "review", "T", commit=c, verdict="accept")
    lab.open("U", needs_owner=True)
    lab.refused("owner", "approve", "U", commit=c, match="nothing to approve")
    lab.gate.do("owner", "approve", "T", commit=c, request="c9")
    assert lab.gate.advance("T")["state"] == "merged"
    for request in ("c9", "c10"):
        lab.refused("owner", "approve", "T", commit=c, request=request)
    assert [e["op"] for e in lab.gate.history()].count("merged") == 1


def test_acting_on_a_stale_summary_changes_nothing(lab):  # noqa: F811
    _, c, _ = lab.deliver(needs_owner=True)
    lab.gate.do("codex", "review", "T", commit=c, verdict="accept")
    stale = page(lab)
    lab.gate.do("owner", "approve", "T", commit=c)
    lab.gate.advance("T")
    assert f"/relay approve T {c[:7]}" in stale
    for who in ("claude", "codex"):
        assert "**T**: merged" in lab.gate.catchup(who) and "/relay approve T" not in lab.gate.catchup(who)
        lab.refused(who, "claim", "T", match="task is merged")
    lab.refused("owner", "approve", "T", commit=c, match="nothing to approve")


# -- scope changes while someone works ---------------------------------------------------------------
def test_work_done_to_the_old_scope_cannot_be_submitted(lab):  # noqa: F811
    lab.open(needs_owner=True)
    old = lab.gate.do("claude", "claim", "T")
    c = lab.push(old, GOOD)
    t = lab.gate.do("codex", "revise", "T", **NARROW)
    assert (t["author"], t["attempt"], t["revision"], t["needs_owner"]) == ("claude", 1, 1, True)
    lab.refused("claude", "submit", "T", run=old["run"], commit=c, match="not the current run")
    lab.refused("codex", "claim", "T", match="held by claude")
    assert "owner narrowed it by phone" in lab.gate.catchup("claude")
    new = lab.gate.do("claude", "resume", "T")
    assert new["spec"] == NARROW["spec"] and new["paths"] == ["src/value.py"] and new["revision"] == 1
    assert "Only value(), no docs" in page(lab)


def test_only_the_owner_can_widen_a_task(lab):  # noqa: F811
    lab.open(paths=["src/value.py"])
    lab.refused("codex", "revise", "T", paths=["src/"], why="more room", match="only the owner")
    lab.refused("antigravity", "revise", "T", **NARROW, match="not owner or coordinator")
    lab.refused("owner", "revise", "T", paths=["relay/rules.py"], why="x", match="agents may only change")
    assert lab.gate.do("owner", "revise", "T", paths=["src/"], why="more room")["paths"] == ["src/"]


def test_revising_throws_away_checks_review_and_approval(lab):  # noqa: F811
    a, c, _ = lab.deliver(needs_owner=True)
    lab.gate.do("codex", "review", "T", commit=c, verdict="accept")
    lab.gate.do("claude", "revise", "T", **NARROW)
    assert lab.gate.advance("T")["state"] == "working"
    lab.refused("owner", "approve", "T", commit=c, match="nothing to approve")
    lab.gate.do("claude", "submit", "T", run=lab.gate.do("claude", "resume", "T")["run"], commit=c)
    assert lab.gate.advance("T")["state"] == "checked"
    # A verdict formed on the old scope arrives late, for the very same commit.
    lab.refused("codex", "review", "T", commit=c, verdict="accept", match="earlier scope")
    lab.refused("codex", "review", "T", commit=c, verdict="accept", revision=0, match="earlier scope")
    lab.gate.do("codex", "review", "T", commit=c, verdict="accept", revision=lab.gate.review_assignment("T")["revision"])


def test_revising_does_not_reset_the_correction_limit(lab):  # noqa: F811
    lab.deliver({"src/value.py": "def value():\n    return 0\n"})
    assert lab.gate.do("codex", "revise", "T", **NARROW)["corrections"] == 1


def test_production_scope_belongs_to_the_owner(lab):  # noqa: F811
    lab.open(production=True)
    lab.refused("codex", "revise", "T", **NARROW, match="not owner")
    assert lab.gate.do("owner", "revise", "T", **NARROW)["production"]


# -- the destination cannot be reached ---------------------------------------------------------------
def test_an_unreachable_repository_leaves_the_outcome_open_not_guessed(lab):  # noqa: F811
    _, c, _ = lab.deliver()
    lab.gate.do("codex", "review", "T", commit=c, verdict="accept")
    os.rename(lab.origin, lab.origin + ".away")
    with pytest.raises((RuntimeError, Refused)):
        lab.gate.advance("T")
    os.rename(lab.origin + ".away", lab.origin)
    assert lab.gate.task("T")["state"] == "reviewed"
    assert lab.new_gate().advance("T")["state"] == "merged" and lab.main() == c
    assert [e["op"] for e in lab.gate.history()].count("merged") == 1


# -- an old request, replayed later by someone who can rerun a workflow --------------------------------
def test_an_approval_that_never_counted_cannot_be_replayed_after_the_scope_changed(lab):  # noqa: F811
    """Anyone who can rerun a workflow replays the original comment, with its author's authority."""
    set_accounts(lab)
    say = lambda who, text, app=None: github.handle(lab.gate, comment(who, text, app))  # noqa: E731
    say("human", "/relay open T\n" + json.dumps({**TASK, "needs_owner": True}))
    a = say("human", "/relay claim T", "claude")["result"]
    c = lab.push(a, GOOD)
    say("human", "/relay submit T\n" + json.dumps({"run": a["run"]}), "claude")
    early = comment("human", f"/relay approve T {c[:7]}")
    assert "nothing to approve" in github.handle(lab.gate, early)["refused"]        # not reviewed yet: never recorded
    say("human", "/relay revise T\n" + json.dumps(NARROW), "claude")
    a = say("human", "/relay resume T", "claude")["result"]
    say("human", "/relay submit T\n" + json.dumps({"run": a["run"], "commit": c}), "claude")
    assert say("codex[bot]", "/relay review T\n" + json.dumps({"commit": c, "verdict": "accept", "revision": 1}))["state"] == "reviewed"
    assert "changed after this was written" in github.handle(lab.gate, early, rerun=True).get("refused", "")
    assert lab.gate.task("T")["approved"] is None
    assert say("human", f"/relay approve T {c[:7]}")["state"] == "merged"


def test_a_failed_owner_reassignment_cannot_be_replayed_onto_a_later_holder(lab):  # noqa: F811
    set_accounts(lab)
    github.handle(lab.gate, comment("human", "/relay open T\n" + json.dumps(TASK)))
    lost = comment("human", '/relay takeover T\n{"why": "stuck"}')                    # its run crashed before recording
    a = github.handle(lab.gate, comment("human", "/relay claim T", "claude"))["result"]
    assert "changed after this was written" in github.handle(lab.gate, lost, rerun=True).get("refused", "")
    assert lab.gate.task("T")["run"] == a["run"]


def test_a_request_whose_run_failed_still_works_if_nothing_changed(lab):  # noqa: F811
    set_accounts(lab)
    github.handle(lab.gate, comment("human", "/relay open T\n" + json.dumps(TASK)))
    lost = comment("human", "/relay claim T", "claude")
    assert github.handle(lab.gate, lost, rerun=True)["state"] == "working"


def test_a_request_id_that_is_not_a_number_does_not_block_the_task(lab):  # noqa: F811
    set_accounts(lab)
    lab.gate.do("human", "open", "T", request="c1", **TASK)
    assert github.handle(lab.gate, comment("human", "/relay claim T", "claude"))["state"] == "working"


# -- a first delivery that something else overtakes is not a replay --------------------------------------
def later(c, seconds=-5):
    """The same comment, written a few seconds ago: a run starts some time after its comment."""
    return {**c, "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + seconds))}


def test_the_owner_can_stop_a_task_while_its_checks_finish(lab):  # noqa: F811
    set_accounts(lab)
    github.handle(lab.gate, comment("human", "/relay open T\n" + json.dumps(TASK)))
    a = github.handle(lab.gate, comment("human", "/relay claim T", "claude"))["result"]
    lab.gate.do("human via claude", "submit", "T", run=a["run"], commit=lab.push(a, GOOD))
    stop = later(comment("human", "/relay cancel T"))
    assert lab.gate.advance("T")["state"] == "checked"
    assert github.handle(lab.gate, stop)["state"] == "cancelled"


def test_a_busy_holder_cannot_hold_off_the_owner(lab):  # noqa: F811
    set_accounts(lab)
    github.handle(lab.gate, comment("human", "/relay open T\n" + json.dumps(TASK)))
    github.handle(lab.gate, comment("human", "/relay claim T", "claude"))
    stop = later(comment("human", '/relay takeover T\n{"why": "it is looping"}'))
    github.handle(lab.gate, comment("human", "/relay resume T", "claude"))
    assert github.handle(lab.gate, stop)["state"] == "open"


def test_two_requests_sent_together_both_count(lab):  # noqa: F811
    set_accounts(lab)
    first, second = comment("human", "/relay open T\n" + json.dumps(TASK)), later(comment("human", "/relay claim T", "claude"))
    assert github.handle(lab.gate, first)["ok"] and github.handle(lab.gate, second)["state"] == "working"
