"""Ways around the gate that a reviewer found by trying to break it. Each story ended badly before it was closed.

The rules behind some of them stand alone in `test_rules.py`."""
import json
import os
import subprocess

import pytest
from test_delegation import TERMS, accounts, away, later, pull, show  # noqa: F401
from test_gate import GOOD, ROOT, lab, sh  # noqa: F401
from test_github import comment

from relay import github
from relay.gate import MAIN

REAL = json.loads((ROOT / "relay/policy.json").read_text())


def work(lab, name, who, files, src=None):  # noqa: F811
    a = lab.gate.do(who, "claim", name)
    c = lab.push(a, files, src=src)
    lab.gate.do(who, "submit", name, run=a["run"])
    return a, c, lab.gate.advance(name)


def test_a_task_cannot_undo_what_main_gained_after_its_check(away):  # noqa: F811
    """Its commit already held the owner's coming change and took it back. Against the older main, that looked like nothing."""
    say = accounts(away)
    fix = pull(away, {"relay/rules.py": "FIXED = True\n"})
    say("/relay delegate night\n" + json.dumps(TERMS))
    away.open()
    _, c, t = work(away, "T", "codex", {"relay/rules.py": None, **GOOD}, src=fix)
    assert t["state"] == "checked"
    assert say(f"/relay adopt 7 {fix}")["ok"]
    away.gate.do("human via claude", "review", "T", commit=c, verdict="accept")
    t = away.gate.advance("T")
    assert t["state"] == "working" and t["corrections"] == 0 and away.main() == fix and "FIXED" in show(away, "relay/rules.py")
    # Once more against the new main, and now it shows.
    a = away.gate.do("codex", "resume", "T")
    away.gate.do("codex", "submit", "T", run=a["run"], commit=c)
    assert "changed outside the task: relay/rules.py" in away.gate.advance("T")["evidence"]["problems"]


def test_the_same_between_two_tasks(away):  # noqa: F811
    away.gate.do("owner", "delegate", "night", **{**TERMS, "paths": ["src/", "docs/"]})
    away.open("A", paths=["docs/x.md"], acceptance="def test_a(): pass")
    away.open("B", paths=["src/value.py"])
    _, first, _ = work(away, "A", "claude", {"docs/x.md": "accepted\n"})
    _, second, t = work(away, "B", "claude", {"docs/x.md": None, **GOOD}, src=first)
    assert t["state"] == "checked"
    for name, c in (("B", second), ("A", first)):
        away.gate.do("codex", "review", name, commit=c, verdict="accept")
    assert away.gate.advance("A")["state"] == "merged"
    assert away.gate.advance("B")["state"] == "working" and away.main() == first


def test_a_branch_replaced_after_its_acceptance_does_not_lock_the_task(away, monkeypatch):  # noqa: F811
    say = accounts(away)
    away.open()
    a, c, _ = work(away, "T", "codex", GOOD)
    away.gate.do("human via claude", "review", "T", commit=c, verdict="accept")
    new = away.push(a, {"src/value.py": "def value(): return 7  # tidy\n"})
    sh("git", "--git-dir", away.origin, "gc", "-q", "--prune=now")
    away.gate = away.new_gate()             # each run on GitHub starts empty
    before = away.main()
    assert "in half an hour" in say(f"/relay approve T {c}")["refused"]           # another gate could be merging it right now
    later(monkeypatch, 1700)
    assert "in half an hour" in say("/relay advance T")["refused"] and away.gate.task("T")["state"] == "merging"
    later(monkeypatch, 1900)
    assert say("/relay advance T")["state"] == "working" and away.main() == before
    a = away.gate.do("codex", "resume", "T")
    away.gate.do("codex", "submit", "T", run=a["run"])
    assert away.gate.advance("T")["state"] == "checked" and away.gate.task("T")["commit"] == new


@pytest.mark.parametrize("name", ["pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini", "setup.cfg", "pyproject.toml", "conftest.py"])
def test_no_file_can_change_how_the_checks_run(lab, name):  # noqa: F811
    lab.set_policy(never_changed=REAL["never_changed"])
    _, _, t = lab.deliver({**GOOD, f"tests/{name}": ""}, paths=["src/value.py", "tests/"])
    assert "files that steer" in t["evidence"]["problems"][0]


def test_a_file_name_that_is_no_text_does_not_stop_the_gate(lab):  # noqa: F811
    lab.open(paths=["src/"])
    a = lab.gate.do("claude", "claim", "T")
    d = lab.tmp / "odd"
    sh("git", "clone", "-q", lab.origin, str(d))
    (d / "src/value.py").write_text(GOOD["src/value.py"])
    for folder in ("src", "docs"):
        (d / folder).mkdir(exist_ok=True)
        with open(os.fsencode(d) + b"/" + folder.encode() + b"/\xff.txt", "w") as f:
            f.write("x")
    lab.commit(d)
    sh("git", "push", "-q", "origin", f"HEAD:refs/heads/{a['branch']}", cwd=d)
    lab.gate.do("claude", "submit", "T", run=a["run"])
    assert lab.gate.advance("T")["evidence"]["problems"] == ["changed outside the task: docs/\ufffd.txt"]


def test_a_revocation_that_overtakes_its_delegation_still_counts(away):  # noqa: F811
    accounts(away)
    first, second = comment("human", "/relay delegate night\n" + json.dumps(TERMS)), comment("human", "/relay revoke night")
    assert github.handle(away.gate, second)["ok"]
    assert "used before" in github.handle(away.gate, first)["refused"]


def test_a_push_whose_answer_was_lost_counts_as_done(away, monkeypatch):  # noqa: F811
    say, real = accounts(away), subprocess.run
    c = pull(away, {"relay/x.py": "x = 1\n"})

    def run(cmd, *args, **more):
        r = real(cmd, *args, **more)
        if "push" in cmd and cmd[-1].endswith(":" + MAIN):
            r.returncode, r.stderr = 128, "Connection reset"
        return r
    monkeypatch.setattr("relay.gate.subprocess.run", run)
    assert say(f"/relay adopt 7 {c}")["state"] == "on main" and away.main() == c
