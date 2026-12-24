import sys
from concurrent.futures import ThreadPoolExecutor

import pytest
from test_gate import TASK, lab  # noqa: F401

from relay import launch

FAKE = '''
import json, subprocess, sys, pathlib
a = json.load(open(sys.argv[1])); work = pathlib.Path(sys.argv[2]); log = pathlib.Path({log!r})
n = len(log.read_text().splitlines()) if log.exists() else 0
with open(log, "a") as f: f.write(json.dumps(a) + "\\n")
step = {steps!r}[min(n, len({steps!r}) - 1)]
r = {{"status": "completed", "verdict": None}}
if "status" in step: r.update(step)
elif "crash" in step: sys.exit(9)
elif "verdict" in step: r.update(step, commit=a["commit"])
else:
    (work / "src/value.py").write_text(step["code"])
    subprocess.run(["git", "add", "-A"], cwd=work, check=True)
    subprocess.run(["git", "-c", "user.name=f", "-c", "user.email=f@localhost", "commit", "-qm", "f"], cwd=work, check=True)
json.dump(r, open(sys.argv[3], "w"))
'''
OK, BAD = {"code": "def value():\n    return 7\n"}, {"code": "def value():\n    return 0\n"}
ACCEPT, REJECT = {"verdict": "accept"}, {"verdict": "reject", "findings": ["no docstring"]}


@pytest.fixture
def go(lab, tmp_path):  # noqa: F811
    lab.open()

    def run(author, reviewer, gate=None, **k):
        adapters = {}
        for name, steps in (("claude", author), ("codex", reviewer)):
            f = tmp_path / f"{name}.py"
            f.write_text(FAKE.format(log=str(tmp_path / f"{name}.log"), steps=steps))
            adapters[name] = [sys.executable, str(f)]
        t, why = launch.run(gate or lab.gate, "T", "claude", "codex", adapters, **k)
        return t["state"], why
    run.lab = lab
    run.calls = lambda n: len((tmp_path / f"{n}.log").read_text().splitlines()) if (tmp_path / f"{n}.log").exists() else 0
    run.log = lambda n: (tmp_path / f"{n}.log").read_text()
    return run


def test_one_call_reaches_main(go):
    assert go([OK], [ACCEPT]) == ("merged", "done")


def test_failed_checks_and_review_findings_go_back_to_the_author(go):
    better = {"code": "def value():\n    'Seven.'\n    return 7\n"}
    assert go([BAD, OK, better], [REJECT, ACCEPT]) == ("merged", "done")
    assert "checks failed" in go.log("claude") and "no docstring" in go.log("claude")


def test_corrections_stop(go):
    steps = [{"code": f"def value():\n    return -{i}\n"} for i in range(9)]
    assert go(steps, [ACCEPT]) == ("escalated", "corrections used up")
    assert go.calls("claude") == 3 and go.calls("codex") == 0


@pytest.mark.parametrize("stop, why", [({"status": "quota", "resets_at": "09:00"}, "quota, retry after 09:00"), ({"crash": 1}, "failed"), ({"status": "odd"}, "failed")])
def test_interrupted_author_keeps_its_claim_and_can_resume(go, stop, why):
    state, said = go([stop, OK], [ACCEPT])
    assert state == "working" and why in said
    assert go([stop, OK], [ACCEPT]) [1].startswith("already held by claude") and go.calls("claude") == 1
    assert go([stop, OK], [ACCEPT], resume=True) == ("merged", "done")
    assert go.lab.gate.task("T")["attempt"] == 1


def test_no_verdict_is_not_approval(go):
    assert go([OK], [{"status": "completed"}, ACCEPT]) == ("checked", "reviewer gave no verdict")
    assert go([OK], [{"status": "completed"}, ACCEPT]) == ("merged", "done")
    assert go.calls("claude") == 1


def test_author_that_changes_nothing_fails_the_checks(go):
    assert go([{"status": "completed"}], [ACCEPT])[0] == "failed"


def test_duplicate_launch_starts_one_agent(go):
    gates = [go.lab.new_gate() for _ in range(3)]
    with ThreadPoolExecutor(3) as x:
        out = list(x.map(lambda g: go([OK], [ACCEPT], gate=g), gates))
    assert go.calls("claude") == 1 and sum(o == ("merged", "done") for o in out) >= 1


def test_a_returning_worker_that_lost_the_task_never_starts(go):
    go([{"status": "quota", "resets_at": "09:00"}, OK], [ACCEPT])
    go.lab.gate.do("codex", "takeover", "T", why="claude is at its limit")
    go.lab.gate.do("antigravity", "claim", "T")
    state, why = go([OK], [ACCEPT], resume=True)
    assert state == "working" and "held by antigravity" in why
    assert go.calls("claude") == 1 and go.calls("codex") == 0
    assert go.lab.gate.task("T")["author"] == "antigravity"
