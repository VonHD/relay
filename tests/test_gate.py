import json
import os
import signal
import subprocess
import sys
import textwrap
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from relay.gate import Gate, LEDGER, MAIN
from relay.rules import Refused

ROOT = Path(__file__).parent.parent
ID = ["-c", "user.name=w", "-c", "user.email=w@localhost"]
GOOD = {"src/value.py": "def value():\n    return 7\n"}
TASK = {"spec": "Add value() returning 7", "paths": ["src/value.py", "src/more.py", "src/evil.py", "src/link"], "acceptance": "from value import value\ndef test_value():\n    assert value() == 7\n"}


def sh(*a, cwd=None):
    return subprocess.run(a, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Lab:
    def __init__(self, tmp):
        self.tmp, self.n = tmp, 0
        self.origin = str(tmp / "origin.git")
        sh("git", "init", "-q", "--bare", "-b", "main", self.origin)
        seed = tmp / "seed"
        for name, text in {"relay/policy.json": (ROOT / "tests/policy.json").read_text(), "tests/test_old.py": "def test_old():\n    assert True\n", "src/app.py": "x = 1\n"}.items():
            (seed / name).parent.mkdir(parents=True, exist_ok=True)
            (seed / name).write_text(text)
        sh("git", "init", "-q", "-b", "main", cwd=seed)
        self.commit(seed)
        sh("git", "push", "-q", self.origin, "main", cwd=seed)
        self.gate = self.new_gate()

    def new_gate(self):
        self.n += 1
        return Gate(self.origin, self.tmp / f"gate{self.n}.git")

    def commit(self, d):
        sh("git", "add", "-A", cwd=d)
        sh("git", *ID, "commit", "-qm", "work", cwd=d)
        return sh("git", "rev-parse", "HEAD", cwd=d)

    def open(self, name="T", **more):
        return self.gate.do("claude", "open", name, **{**TASK, **more})

    def push(self, a, files, src=None):
        self.n += 1
        d = self.tmp / f"work{self.n}"
        sh("git", "clone", "-q", self.origin, str(d))
        if src:
            sh("git", "checkout", "-q", src, cwd=d)
        for f, text in files.items():
            (d / f).parent.mkdir(parents=True, exist_ok=True)
            if text is None:
                (d / f).unlink()
            elif text.startswith("->"):
                (d / f).symlink_to(text[2:])
            else:
                (d / f).write_text(text)
        c = self.commit(d)
        sh("git", "push", "-q", "-f", "origin", f"HEAD:refs/heads/{a['branch']}", cwd=d)
        return c

    def deliver(self, files=GOOD, name="T", who="claude", **more):
        self.open(name, **more)
        a = self.gate.do(who, "claim", name)
        c = self.push(a, files)
        self.gate.do(who, "submit", name, run=a["run"])
        return a, c, self.gate.advance(name)

    def main(self):
        return sh("git", "--git-dir", self.origin, "rev-parse", "main")

    def set_policy(self, **changes):
        seed = self.tmp / "seed"
        p = json.loads((seed / "relay/policy.json").read_text())
        for k, v in changes.items():
            p[k] = {**(p.get(k) or {}), **v} if isinstance(v, dict) else v
        (seed / "relay/policy.json").write_text(json.dumps(p))
        self.commit(seed)
        sh("git", "push", "-q", self.origin, "main", cwd=seed)

    def refused(self, *a, match=None, **k):
        with pytest.raises(Refused, match=match):
            self.gate.do(*a, **k)


@pytest.fixture
def lab(tmp_path):
    os.chmod(tmp_path, 0o755)
    return Lab(tmp_path)


def test_whole_path_across_providers(lab):
    before = lab.main()
    a, c, t = lab.deliver()
    assert t["state"] == "checked" and t["evidence"]["tests"] == 2 and lab.main() == before
    lab.gate.do("codex", "review", "T", commit=c, verdict="accept")
    assert lab.gate.advance("T")["state"] == "merged" and lab.main() == c
    assert [e["op"] for e in lab.gate.history()] == ["open", "claim", "submit", "checked", "review", "merge", "merged"]


def test_any_provider_can_be_author_and_coordinate(lab):
    lab.gate.do("codex", "open", "T", **TASK)
    a = lab.gate.do("antigravity", "claim", "T")
    c = lab.push(a, GOOD)
    lab.gate.do("antigravity", "submit", "T", run=a["run"])
    lab.gate.advance("T")
    lab.gate.do("claude", "review", "T", commit=c, verdict="accept")
    assert lab.gate.advance("T")["state"] == "merged"


def test_one_claim_wins_a_race(lab):
    lab.open()
    gates = [lab.new_gate() for _ in range(6)]

    def go(g):
        try:
            return bool(g.do("claude", "claim", "T"))
        except Refused:
            return False
    with ThreadPoolExecutor(6) as x:
        assert sum(x.map(go, gates)) == 1


def test_unrelated_events_in_a_race_all_land(lab):
    for i in range(5):
        lab.open(f"T{i}")
    gates = [lab.new_gate() for _ in range(5)]
    with ThreadPoolExecutor(5) as x:
        list(x.map(lambda i: gates[i].do("claude", "claim", f"T{i}"), range(5)))
    assert all(t["state"] == "working" for t in lab.gate.tasks().values())


@pytest.mark.parametrize("files, problem", [
    ({"src/value.py": "def value():\n    return 0\n"}, "checks failed"),
    ({**GOOD, "tests/test_old.py": "def test_old(): pass\n"}, "outside the task"),
    ({**GOOD, "tests/test_old.py": None}, "outside the task"),
    ({**GOOD, "relay/policy.json": "{}"}, "outside the task"),
    ({**GOOD, "relay_acceptance/test_acceptance.py": "def test_value(): pass\n"}, "outside the task"),
    ({"src/value.py": "import os\nos._exit(0)\n"}, "without a report"),
    ({"src/value.py": "import pytest\npytest.skip(allow_module_level=True)\n"}, "acceptance tests passed"),
    ({**GOOD, "src/link": "->/etc/passwd"}, "links"),
])
def test_bad_work_never_passes(lab, files, problem):
    before = lab.main()
    _, _, t = lab.deliver(files)
    assert t["state"] == "failed" and problem in " ".join(t["evidence"]["problems"])
    assert lab.main() == before


def test_existing_tests_are_restored_even_when_tests_may_change(lab):
    sabotage = {"src/app.py": "x = 1\n", "tests/test_old.py": "def test_old():\n    assert False\n", "tests/test_new.py": "def test_new():\n    pass\n", **GOOD}
    _, _, t = lab.deliver(sabotage, paths=["src/value.py", "src/app.py", "tests/"])
    assert t["state"] == "checked" and t["evidence"]["tests"] == 3


def test_checks_time_out_and_kill_children(lab):
    lab.set_policy(check={"timeout": 3})
    _, _, t = lab.deliver({"src/value.py": "import subprocess, time\nsubprocess.Popen(['sleep', '4242'])\ntime.sleep(99)\n"})
    assert t["evidence"]["problems"] == ["checks timed out"]
    assert subprocess.run(["pgrep", "-f", "sleep 4242"]).returncode == 1


@pytest.mark.skipif(os.geteuid() != 0, reason="only root can drop privileges")
def test_candidate_code_runs_unprivileged_without_our_environment(lab, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    code = "import os\ndef value():\n    assert os.geteuid() != 0 and 'GITHUB_TOKEN' not in os.environ\n    return 7\n"
    assert lab.deliver({"src/value.py": code})[2]["state"] == "checked"


def test_corrections_are_bounded_then_only_the_owner_can_reopen(lab):
    a, _, t = lab.deliver({"src/value.py": "def value(): return 0\n"})
    for i in range(1, 3):
        lab.refused("claude", "submit", "T", run=a["run"], match="already failed")
        lab.push(a, {"src/value.py": f"def value(): return -{i}\n"})
        lab.gate.do("claude", "submit", "T", run=a["run"])
        t = lab.gate.advance("T")
    assert t["state"] == "escalated"
    lab.push(a, GOOD)
    lab.refused("claude", "submit", "T", run=a["run"], match="escalated")
    lab.refused("claude", "takeover", "T", why="again", match="only the owner")
    assert lab.gate.do("owner", "takeover", "T", why="new plan")["state"] == "open"


def test_review_rejection_counts_as_a_correction_and_reaches_the_author(lab):
    a, c, _ = lab.deliver()
    t = lab.gate.do("codex", "review", "T", commit=c, verdict="reject", findings=["name is vague"])
    assert t["state"] == "failed" and t["corrections"] == 1 and "name is vague" in t["evidence"]["problems"]


def test_replaced_worker_cannot_affect_the_new_attempt(lab):
    lab.open()
    old = lab.gate.do("claude", "claim", "T")
    lab.refused("codex", "claim", "T", match="held by claude")
    lab.refused("codex", "submit", "T", run=old["run"])
    lab.gate.do("codex", "takeover", "T", why="claude is out of quota")
    new = lab.gate.do("claude", "claim", "T")        # same account, new attempt
    lab.push(old, {"src/value.py": "def value(): return 0\n"})
    lab.refused("claude", "submit", "T", run=old["run"], match="current run")
    c = lab.push(new, GOOD)
    lab.gate.do("claude", "submit", "T", run=new["run"])
    assert lab.gate.advance("T")["commit"] == c


def test_resuming_shuts_out_the_interrupted_process(lab):
    lab.open()
    old = lab.gate.do("claude", "claim", "T")
    lab.refused("codex", "resume", "T", match="held by claude")
    new = lab.gate.do("claude", "resume", "T")
    assert new["attempt"] == old["attempt"] == 1
    lab.push(new, GOOD)
    lab.refused("claude", "submit", "T", run=old["run"], match="current run")
    assert lab.gate.do("claude", "submit", "T", run=new["run"])["state"] == "checking"


def test_submitted_commit_must_be_on_the_branch(lab):
    lab.open()
    a = lab.gate.do("claude", "claim", "T")
    c = lab.push(a, GOOD)
    lab.push(a, {"src/value.py": "def value(): return 1\n"})       # force-pushed over c
    lab.gate.do("claude", "submit", "T", run=a["run"], commit=c)
    assert "no longer on its branch" in lab.gate.advance("T")["evidence"]["problems"][0]


def test_review_rules(lab):
    _, c, _ = lab.deliver()
    lab.refused("claude", "review", "T", commit=c, verdict="accept", match="own work")
    lab.refused("owner", "review", "T", commit=c, verdict="accept", match="not reviewer")
    lab.refused("stranger", "review", "T", commit=c, verdict="accept")
    lab.refused("codex", "review", "T", commit="0" * 40, verdict="accept", match="different commit")
    lab.refused("relay-gate", "review", "T", commit=c, verdict="accept", match="outside identity")
    lab.refused("codex", "merge", "T", match="unknown request")
    lab.refused("codex", "checked", "T", commit=c, ok=True, match="unknown request")


def test_same_provider_cannot_review(lab):
    lab.set_policy(actors={"claude-2": {"roles": ["reviewer"], "provider": "anthropic"}})
    _, c, _ = lab.deliver()
    lab.refused("claude-2", "review", "T", commit=c, verdict="accept", match="different provider")


def test_new_commits_after_checks_are_not_merged(lab):
    a, c, _ = lab.deliver()
    lab.push(a, {"src/evil.py": "boom = 1\n"}, src=c)
    lab.gate.do("codex", "review", "T", commit=c, verdict="accept")
    assert lab.gate.advance("T")["merged"] == c and lab.main() == c


def test_owner_approval_is_for_one_commit(lab):
    before = lab.main()
    a, c, _ = lab.deliver(needs_owner=True)
    lab.refused("owner", "approve", "T", commit=c, match="while checked")
    lab.gate.do("codex", "review", "T", commit=c, verdict="accept")
    assert lab.gate.advance("T")["state"] == "reviewed" and lab.main() == before
    lab.refused("claude", "approve", "T", commit=c, match="not owner")
    lab.gate.do("owner", "approve", "T", commit=c)
    c2 = lab.push(a, {"src/more.py": "y = 2\n"}, src=c)
    t = lab.gate.do("claude", "submit", "T", run=a["run"])
    assert t["approved"] is None and t["review"] is None
    lab.gate.advance("T")
    lab.gate.do("codex", "review", "T", commit=c2, verdict="accept")
    assert lab.gate.advance("T")["state"] == "reviewed" and lab.main() == before
    lab.gate.do("owner", "approve", "T", commit=c2)
    assert lab.gate.advance("T")["state"] == "merged" and lab.main() == c2


def test_delegation_never_expands_privileges(lab):
    lab.refused("claude", "open", "T", **{**TASK, "paths": [".github/"]}, match="may only change")
    lab.refused("claude", "open", "T", **{**TASK, "paths": ["src/../relay/"]}, match="relative")
    lab.refused("claude", "open", "T", **{**TASK, "max_corrections": 50}, match="at most")
    lab.refused("antigravity", "open", "T", **TASK, match="not coordinator")
    assert lab.open("A", paths=["src/owner_only/x.py"], needs_owner=False)["needs_owner"]
    assert lab.open("B", paths=["src/"], needs_owner=False)["needs_owner"]      # src/ contains src/owner_only/
    assert not lab.open("C", paths=["src/value.py"])["needs_owner"]


def test_production_ownership_needs_the_owner(lab):
    lab.open(production=True)
    lab.gate.do("claude", "claim", "T")
    lab.refused("codex", "takeover", "T", why="silent for a day", match="not owner")
    lab.refused("codex", "cancel", "T", match="not owner")
    assert lab.gate.do("owner", "takeover", "T", why="handover")["state"] == "open"


def test_main_moving_sends_work_back_without_costing_a_correction(lab):
    _, c1, _ = lab.deliver(name="A", paths=["src/value.py"])
    a = lab.gate.do("claude", "open", "B", **{**TASK, "paths": ["src/value.py"], "acceptance": "from value import value\ndef test_v():\n    assert value() == 7\n"}) and lab.gate.do("claude", "claim", "B")
    c2 = lab.push(a, {"src/value.py": "def value():\n    return 3 + 4\n"})
    lab.gate.do("claude", "submit", "B", run=a["run"])
    lab.gate.advance("B")
    for n, c in (("A", c1), ("B", c2)):
        lab.gate.do("codex", "review", n, commit=c, verdict="accept")
    assert lab.gate.advance("A")["state"] == "merged"
    t = lab.gate.advance("B")
    assert t["state"] == "working" and t["corrections"] == 0 and lab.main() == c1


def test_two_gates_advancing_together_merge_once(lab):
    _, c, _ = lab.deliver(paths=["src/value.py"])
    lab.gate.do("codex", "review", "T", commit=c, verdict="accept")
    gates = [lab.new_gate() for _ in range(4)]
    with ThreadPoolExecutor(4) as x:
        assert {t["state"] for t in x.map(lambda g: g.advance("T"), gates)} <= {"merged", "merging"}
    assert [e["op"] for e in lab.gate.history()].count("merged") == 1


def test_gate_killed_during_checks_recovers(lab):
    slow = {"src/value.py": "import time\ntime.sleep(2)\ndef value():\n    return 7\n"}
    lab.open()
    a = lab.gate.do("claude", "claim", "T")
    lab.push(a, slow)
    lab.gate.do("claude", "submit", "T", run=a["run"])
    cmd = [sys.executable, "-m", "relay", "--remote", lab.origin, "--dir", str(lab.tmp / "g.git"), "advance", "T"]
    p = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL, start_new_session=True)
    time.sleep(1.5)
    assert p.poll() is None
    os.killpg(p.pid, signal.SIGKILL)
    p.wait()
    assert lab.gate.task("T")["state"] == "checking"
    subprocess.run(cmd, cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    assert lab.gate.task("T")["state"] == "checked"
    assert [e["op"] for e in lab.gate.history()].count("checked") == 1


@pytest.mark.parametrize("pushed", [False, True])
def test_gate_killed_during_merge_recovers(lab, pushed):
    _, c, _ = lab.deliver(paths=["src/value.py"])
    lab.gate.do("codex", "review", "T", commit=c, verdict="accept")
    lab.gate.record("T", "relay-gate", "merge", {})       # crash here, before or after main is pushed
    if pushed:
        lab.gate.push(c, MAIN, lab.main())
    assert lab.new_gate().advance("T")["state"] == "merged" and lab.main() == c


def test_malformed_requests_are_refused_and_leave_no_trace(lab):
    lab.open()
    before = lab.gate.fetch(LEDGER)
    lab.refused("claude", "review", "T")
    lab.refused("claude", "claim", "../x", match="bad task name")
    lab.refused("claude", "claim", "nope", match="no such task")
    lab.refused("claude", "open", "U", **{**TASK, "acceptance": "def test("}, match="parse")
    lab.refused("claude", "open", "U", **{**TASK, "acceptance": "x = 1"}, match="at least one")
    assert lab.gate.fetch(LEDGER) == before


def test_a_slow_check_of_an_earlier_scope_does_not_count(lab):
    """Two gate processes run at once on GitHub. The first is still checking when the scope changes."""
    lab.open()
    a = lab.gate.do("claude", "claim", "T")
    c = lab.push(a, GOOD)
    lab.gate.do("claude", "submit", "T", run=a["run"])
    slow, other, check = lab.new_gate(), lab.new_gate(), Gate.check

    def overtaken(task, t):
        result = check(slow, task, t)
        other.do("claude", "revise", "T", why="8 now", acceptance=TASK["acceptance"].replace("7", "8"))
        run = other.do("claude", "resume", "T")["run"]
        other.do("claude", "submit", "T", run=run, commit=c)
        return result
    slow.check = overtaken
    assert slow.advance("T")["state"] == "checking"         # passed the old tests, says nothing about the new ones
    assert other.advance("T")["state"] == "failed"


def test_a_change_cannot_hide_files_from_the_checks(lab):
    """`git archive` would leave out what a .gitattributes marks export-ignore, but the merge would still bring it in."""
    more = {"paths": ["src/", "tests/"]}
    hidden = {"tests/test_new.py": "def test_new():\n    assert False\n"}
    _, _, t = lab.deliver({**GOOD, **hidden}, **more)
    assert t["state"] == "failed"
    _, _, t = lab.deliver({**GOOD, **hidden, "tests/.gitattributes": "test_new.py export-ignore\n"}, name="U", **more)
    assert t["state"] == "failed"


def test_attributes_on_main_cannot_hide_the_protected_tests(lab):
    seed = lab.tmp / "seed"
    (seed / "tests/.gitattributes").write_text("test_old.py export-ignore\n")
    lab.commit(seed)
    sh("git", "push", "-q", lab.origin, "main", cwd=seed)
    _, _, t = lab.deliver({**GOOD, "tests/test_old.py": "def test_old():\n    pass\n\ndef test_more():\n    pass\n"}, paths=["src/value.py", "tests/"])
    assert t["evidence"]["tests"] == 2
