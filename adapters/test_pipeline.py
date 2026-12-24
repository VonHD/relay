"""One task through the real gate and the real provider CLIs, with a fake model. No account is used.

Every author/reviewer pair must behave the same, because the gate does not know who is who.
"""
import base64, json, os, pathlib, sys, threading

import pytest

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "tests")]
import test_adapter  # noqa: E402
from relay import launch  # noqa: E402
from test_gate import lab  # noqa: E402,F401

CLASSES = {"claude": test_adapter.Claude, "codex": test_adapter.Codex, "antigravity": test_adapter.Antigravity}
PAIRS = [(a, r) for a in CLASSES for r in CLASSES if a != r]


def mark(name, text):
    return f"{name}:{base64.b64encode(text.encode()).decode()}:"


def code(n):
    return json.dumps({"path": "src/value.py", "content": f"def value():\n    return {n}\n"})


@pytest.fixture
def worker(tmp_path):
    """Gives each provider its own signed-in home and returns the command the launcher runs."""
    opened = []

    def make(provider):
        case = CLASSES[provider]("test_timeout")
        case.setUp()
        opened.append(case)
        wrapper = tmp_path / f"{provider}.py"
        flags = ["--provider", provider, *[f for n in case.pass_env for f in ("--pass-env", n)], *case.flags]
        wrapper.write_text(f"import os, sys\nos.execve(sys.executable, [sys.executable, {str(HERE / 'adapter.py')!r}, *{flags!r}, *sys.argv[1:]], {case.env!r})\n")
        return [sys.executable, str(wrapper)], case.server
    yield make
    for case in opened:
        case.doCleanups()


@pytest.mark.parametrize("author, reviewer", PAIRS)
def test_change_is_corrected_reviewed_and_merged(lab, worker, author, reviewer):  # noqa: F811
    lab.open(spec="Add value() returning 7. " + mark("FAKE_WRITE", code(0)) + mark("FAKE_FIX", code(7)))
    (a, a_model), (r, r_model) = worker(author), worker(reviewer)
    t, why = launch.run(lab.gate, "T", author, reviewer, {author: a, reviewer: r})
    assert (t["state"], why) == ("merged", "done"), t
    assert t["corrections"] == 1
    assert t["merged"] and lab.main() == t["commit"]
    assert a_model.calls and r_model.calls, "both providers' own programs must have asked their model"
