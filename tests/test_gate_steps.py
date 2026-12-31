"""What the gate refuses before any rule is asked, and how it looks at a change before running it. Real git, small steps.

`test_gate.py` plays whole stories. Here every guard in `gate.py` stands alone, as `test_rules.py` does for the rules."""
from pathlib import Path

import pytest
from test_gate import GOOD, ID, TASK, lab, sh  # noqa: F401

from relay.gate import LEDGER, MAIN, Conflict, Gate
from relay.rules import Refused

NOWHERE = "0" * 39 + "1"


@pytest.mark.parametrize("actor, op, name, args, why", [
    ("claude", "merge", "T", {}, "unknown request merge"), ("claude", "checked", "T", {}, "unknown request"), ("claude", "asked", "T", {}, "unknown request"), ("relay-gate", "cancel", "T", {}, "outside identity"),
    ("claude", "cancel", "../T", {}, "bad task name"), ("claude", "submit", "../T", {"run": "r"}, "bad task name"), ("claude", "submit", "no", {"run": "r"}, "no such task"),
    ("claude", "note", "a/b", {"kind": "fact", "text": "x"}, "bad note name"), ("owner", "adopt", "main", {"commit": "a" * 40}, "by its number"), ("claude", "adopt", "main", {"commit": "a" * 40}, "not owner"),
    ("owner", "adopt", "9", {"commit": "a" * 40}, "latest commit")])
def test_requests_the_gate_does_not_take(lab, actor, op, name, args, why):  # noqa: F811
    lab.open()
    before = lab.gate.fetch(LEDGER)
    with pytest.raises(Refused, match=why):
        lab.gate.do(actor, op, name, **args)
    assert lab.gate.fetch(LEDGER) == before


def test_git_errors_are_never_taken_for_an_answer(lab):  # noqa: F811
    g, main = lab.gate, lab.main()
    g.fetch(MAIN)
    with pytest.raises(RuntimeError, match="git show"):
        g.git("show", "nothing")
    assert g.git("show", "nothing", check=False) == ""
    with pytest.raises(RuntimeError, match="cannot compare"):
        g.is_ancestor(NOWHERE, main)
    assert g.is_ancestor(main, main) and g.fetch("refs/heads/none") is None and g.remote_commit("refs/heads/none") is None
    child = g.git("commit-tree", f"{main}^{{tree}}", "-p", main, stdin=b"x")
    with pytest.raises(Conflict):
        g.push(child, "refs/heads/main", NOWHERE)            # somebody else moved it
    hook = Path(lab.origin, "hooks/pre-receive")
    hook.write_text("#!/bin/sh\necho locked >&2\nexit 1\n")
    hook.chmod(0o755)
    with pytest.raises(RuntimeError, match="push to refs/heads/main refused"):
        g.push(child, "refs/heads/main", main)              # the server says no, and nobody moved anything
    assert lab.main() == main


def test_before_anything_is_recorded(lab):  # noqa: F811
    assert lab.gate.history() == [] and lab.gate.tasks() == {} and lab.gate.notes() == {}
    assert "Everything so far" in lab.gate.catchup("claude")
    with pytest.raises(Refused, match="no such task"):
        lab.gate.task("T")


@pytest.fixture
def looked_at(lab, monkeypatch):  # noqa: F811
    """What the gate says about a commit on the task's branch before it runs anything."""
    a = {"branch": "relay/T/a1"}
    ran = []
    monkeypatch.setattr(Gate, "run_checks", lambda self, policy, t, base: ran.append(t["commit"]) or ([], 1, ""))

    def look(files=None, commit=None, paths=("src/",), push=True):
        if push:
            made = lab.push(a, files or GOOD)
        ran.clear()
        found = lab.gate.check("T", {"attempt": 1, "commit": commit or made, "paths": list(paths)})
        assert found["ok"] == (not found["problems"]) == bool(ran)       # nothing is run once something is wrong
        return found["problems"]
    look.lab, look.branch = lab, a["branch"]
    return look


def test_a_good_change_is_run(looked_at):
    assert looked_at() == []


@pytest.mark.parametrize("files, why", [
    ({"README": "x"}, "outside the task: README"), ({"src/ok.py": "", "tests/t.py": ""}, "outside the task: tests/t.py"), ({"src/app.py": None, "docs/a": ""}, "outside the task: docs/a"),
    ({"src/link": "->/etc/passwd"}, "links and submodules are not accepted: src/link"), ({"src/ü b.py": "", "other/ü b": ""}, "outside the task: other/ü b")])
def test_changes_that_are_never_run(looked_at, files, why):
    assert looked_at(files) == [f"changed {why}" if why.startswith("outside") else why]


def test_a_commit_that_changes_nothing(looked_at):
    d = looked_at.lab.tmp / "empty"
    sh("git", "clone", "-q", looked_at.lab.origin, str(d))
    sh("git", *ID, "commit", "-q", "--allow-empty", "-m", "x", cwd=d)
    sh("git", "push", "-q", "origin", f"HEAD:refs/heads/{looked_at.branch}", cwd=d)
    assert looked_at(commit=sh("git", "rev-parse", "HEAD", cwd=d), push=False) == ["no changes"]


def test_the_gate_itself_and_files_that_steer_are_off_limits_whatever_the_task_says(looked_at):
    looked_at.lab.set_policy(never_changed=["AGENTS.md", ".claude"])
    everything = ["src/", "relay/", ".github/"]
    assert looked_at({"relay/rules.py": "x"}, paths=everything) == ["changed outside the task: relay/rules.py"]
    assert looked_at({".github/workflows/x.yml": "x"}, paths=everything) == ["changed outside the task: .github/workflows/x.yml"]
    for path in ("src/AGENTS.md", "src/.claude/settings.json"):
        assert looked_at({path: "x"}) == [f"files that steer agents or tests can't be changed by a task: {path}"]


def test_a_commit_the_gate_cannot_place(looked_at):
    lab, gone = looked_at.lab, ["the submitted commit is no longer on its branch"]  # noqa: F811
    assert looked_at(commit=NOWHERE, push=False) == gone            # no branch at all
    first = lab.push({"branch": looked_at.branch}, GOOD)
    assert looked_at(commit=NOWHERE, push=False) == gone            # no such commit
    assert looked_at({"src/value.py": "x = 2\n"}, commit=first) == gone         # replaced by a forced push; the gate still knows the old one
    d = lab.tmp / "strange"
    (d / "src").mkdir(parents=True)
    (d / "src/value.py").write_text("x = 3\n")
    sh("git", "init", "-q", cwd=d)
    c = lab.commit(d)
    sh("git", "push", "-q", "-f", lab.origin, f"HEAD:refs/heads/{looked_at.branch}", cwd=d)
    assert looked_at(commit=c, push=False) == ["shares no history with main"]


def test_only_a_checked_task_is_given_to_a_reviewer(lab):  # noqa: F811
    lab.open()
    with pytest.raises(Refused, match="nothing to review while open"):
        lab.gate.review_assignment("T")


def test_a_submit_names_the_branch_tip_unless_it_names_a_commit(lab):  # noqa: F811
    lab.open()
    a = lab.gate.do("claude", "claim", "T")
    with pytest.raises(Refused, match="full commit id"):
        lab.gate.do("claude", "submit", "T", run=a["run"])          # nothing pushed yet
    first = lab.push(a, GOOD)
    tip = lab.push(a, {**GOOD, "src/more.py": "y = 1\n"}, src="origin/" + a["branch"])
    assert lab.gate.do("claude", "submit", "T", run=a["run"], commit=first)["commit"] == first
    lab.gate.do("claude", "revise", "T", why="w", spec="again")
    a = lab.gate.do("claude", "resume", "T")
    assert lab.gate.do("claude", "submit", "T", run=a["run"])["commit"] == tip


def test_who_gets_the_answer_to_a_repeated_claim(lab):  # noqa: F811
    lab.open()
    a = lab.gate.do("claude", "claim", "T", request="5")
    assert lab.gate.repeated("claude", "claim", "T", "5")["run"] == a["run"]
    for who, op, request in (("codex", "claim", "5"), ("claude", "submit", "5"), ("claude", "claim", "4")):
        assert lab.gate.repeated(who, op, "T", request) == {}
    lab.gate.do("claude", "suspend", "T", run=a["run"], why="limit")
    assert lab.gate.repeated("claude", "claim", "T", "5") == {}     # something happened since


def test_the_assignment_an_author_gets(lab):  # noqa: F811
    lab.open(max_corrections=1)
    a = lab.gate.do("claude", "claim", "T")
    assert {k: v for k, v in a.items() if k != "run"} == {"task": "T", "role": "author", "attempt": 1, "revision": 0, "branch": "relay/T/a1", "base": lab.main(), "spec": TASK["spec"], "paths": TASK["paths"],
                                                          "previous": None, "corrections_left": 1}
