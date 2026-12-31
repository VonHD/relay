"""The workflow's three jobs, played with the real entry points. The job that runs code from a task must have nothing worth taking."""
import json
import re
import subprocess

import pytest
import yaml
from test_gate import GOOD, ROOT, TASK, lab, sh  # noqa: F401
from test_github import comment, set_accounts

from relay import checks, github
from relay.gate import LEDGER, MAIN, Gate

JOBS = yaml.safe_load((ROOT / ".github/workflows/relay.yml").read_text())["jobs"]
BREAKS = "\ndef value():\n    return 7\nimport os, atexit\nos.write(1, b'x' * 9000)\natexit.register(lambda: open(os.environ['HOME'] + '/report.xml', 'w').write({!r}))\n"


def test_only_jobs_that_run_nothing_from_a_task_hold_anything():
    check = json.dumps(JOBS["check"])
    assert JOBS["check"]["permissions"] == {} and not {"environment", "secrets", "container", "env"} & set(JOBS["check"])
    assert "secrets" not in check and "github.token" not in check and "GITHUB_TOKEN" not in check and "start.sh" not in check
    keyed = {n for n, j in JOBS.items() if "RELAY_DEPLOY_KEY" in json.dumps(j)}
    assert keyed == {"gate", "record"} == set(JOBS) - {"check"} and all(JOBS[n]["environment"] == "relay-gate" for n in keyed)
    for n in keyed:
        runs = " ".join(s["run"] for s in JOBS[n]["steps"])
        assert "python3" not in runs and set(re.findall(r"start\.sh (\w+)", runs)) == {n}
    assert "always()" in JOBS["record"]["if"]                     # or a check that broke down would leave its task stuck


@pytest.mark.parametrize("result, clones, recorded", [("ok", [0], ["ok"]), ("ok", [1, 0], []), ("x" * 200_000, [0], [""])])
def test_only_a_result_too_big_to_hand_over_is_recorded_as_none(tmp_path, result, clones, recorded):
    """The real steps of `record`, with a stand-in for git. A clone that fails for a moment must not cost the author a correction."""
    (tmp_path / "clones").write_text("".join(f"{c}\n" for c in clones))
    (tmp_path / "git").write_text(f"""#!/bin/bash
cd {tmp_path}; code=$(head -1 clones); sed -i 1d clones; [ "$code" = 0 ] || exit 128
mkdir -p gate/relay; printf '#!/bin/bash\\necho "[$RELAY_RESULT]" >> {tmp_path}/recorded\\n' > gate/relay/start.sh; chmod +x gate/relay/start.sh
""")
    (tmp_path / "git").chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path), "GITHUB_REPOSITORY": "o/r"}
    failed = False
    for step in JOBS["record"]["steps"][:2]:
        if failed == (step.get("if") == "failure()"):
            try:
                failed = subprocess.run(["bash", "-c", step["run"]], env={**env, **({"RELAY_RESULT": result} if "RELAY_RESULT" in step["env"] else {})}, capture_output=True).returncode != 0
            except OSError:             # as on GitHub: too long for the environment of a program
                failed = True
    f = tmp_path / "recorded"
    assert (f.read_text().split() if f.exists() else []) == [f"[{r}]" for r in recorded]


@pytest.fixture
def github_runs(lab, tmp_path, monkeypatch):  # noqa: F811
    """Plays one comment through the jobs. Each job starts with an empty folder and only what the workflow gives it."""
    set_accounts(lab)
    replies = []
    monkeypatch.setattr(github, "api", lambda method, path, body=None, token=None: replies.append(body["body"]))
    n = [0]

    def job(name, event, **env):
        n[0] += 1
        out = tmp_path / f"out{n[0]}"
        for k in ("GITHUB_TOKEN", "RELAY_ORDER", "RELAY_RESULT"):
            monkeypatch.delenv(k, raising=False)
        given = {"RELAY_REMOTE": lab.origin, "RELAY_DIR": str(tmp_path / f"dir{n[0]}"), "GITHUB_OUTPUT": str(out), "RELAY_ATTEMPT": "1", **({} if name == "check" else {"GITHUB_TOKEN": "x"}), **env}
        for k, v in given.items():
            monkeypatch.setenv(k, v)
        (tmp_path / "event.json").write_text(json.dumps(event))
        monkeypatch.setattr("sys.argv", ["github", name, "-" if name == "check" else str(tmp_path / "event.json")])
        github.main()
        lines = out.read_text().splitlines() if out.exists() else []
        assert len(lines) <= 1
        return lines[0].split("=", 1)[1] if lines else ""

    def run(who, text, app=None, between=lambda result: result):
        event = {"comment": comment(who, text, app), "issue": {"number": 1}, "repository": {"full_name": "o/r"}}
        replies.clear()
        order = job("gate", event)
        if order:
            assert not replies
            job("record", event, RELAY_ORDER=order, RELAY_RESULT=between(job("check", event, RELAY_ORDER=order)))
        assert len(replies) == 1
        return json.loads(replies[0].split("```json\n")[1].split("\n```")[0])
    run.job = job
    return run


def handed_in(lab, run, files):  # noqa: F811
    run("human", "/relay open T\n" + json.dumps(TASK), "claude")
    a = run("human", "/relay claim T", "claude")["result"]
    c = lab.push(a, files)
    return c, lambda **k: run("human", "/relay submit T\n" + json.dumps({"run": a["run"]}), "claude", **k)


def test_a_good_change_goes_through_all_three_jobs(lab, github_runs):  # noqa: F811
    c, submit = handed_in(lab, github_runs, GOOD)
    answer = submit()
    assert (answer["state"], answer["commit"], answer["evidence"]["tests"]) == ("checked", c, 2) and answer["evidence"]["main"] == lab.main()


def test_a_bad_change_fails_and_one_outside_its_task_never_reaches_the_checks(lab, github_runs):  # noqa: F811
    _, submit = handed_in(lab, github_runs, {"src/value.py": "def value():\n    return 8\n"})
    answer = submit()
    assert answer["state"] == "failed" and answer["evidence"]["problems"] == ["checks failed"] and "assert 8 == 7" in answer["evidence"]["output"]
    a = lab.gate.task("T")
    lab.push({"branch": "relay/T/a1"}, {"src/app.py": "x = 2\n"})
    never = lambda result: pytest.fail("the checks ran")  # noqa: E731
    answer = github_runs("human", "/relay submit T\n" + json.dumps({"run": a["run"]}), "claude", between=never)
    assert "outside the task: src/app.py" in answer["evidence"]["problems"][0]


@pytest.mark.parametrize("result", ["", "[]", "{}", "nonsense", "null", '{"problems": 1, "tests": 1, "output": ""}', '{"problems": [], "tests": null, "output": ""}', '{"problems": [], "tests": 1e999, "output": ""}', "[" * 100_000])
def test_a_check_that_broke_down_counts_as_failed(lab, github_runs, result):  # noqa: F811
    _, submit = handed_in(lab, github_runs, GOOD)
    answer = submit(between=lambda _: result)
    assert answer["state"] == "failed" and answer["evidence"]["problems"] == [checks.NO_RESULT]


def test_a_result_can_not_name_another_commit_or_decide_more_than_the_checks(lab, github_runs):  # noqa: F811
    c, submit = handed_in(lab, github_runs, GOOD)
    forged = {"problems": [], "tests": 1, "output": "o" * 9000, "ok": False, "commit": "f" * 40, "main": "f" * 40, "state": "merged", "attempt": 9}
    t = submit(between=lambda _: json.dumps(forged))
    assert (t["state"], t["commit"], t["evidence"]["commit"], t["evidence"]["main"]) == ("checked", c, c, lab.main()) and len(t["evidence"]["output"]) == 3000


def test_a_late_result_is_not_recorded_for_what_came_after(lab, github_runs):  # noqa: F811
    _, submit = handed_in(lab, github_runs, GOOD)

    def cancelled(result):
        lab.gate.do("human", "cancel", "T")
        return result
    assert submit(between=cancelled)["state"] == "cancelled" and lab.gate.task("T")["evidence"] is None


def test_a_task_left_in_the_middle_can_be_picked_up(lab, github_runs):  # noqa: F811
    c, _ = handed_in(lab, github_runs, GOOD)
    lab.gate.do("human via claude", "submit", "T", run=lab.gate.task("T")["run"])         # the machine died here
    assert github_runs("human", "/relay advance T", "claude")["state"] == "checked"


def test_a_result_is_never_about_another_commit_than_its_order(lab, github_runs, monkeypatch):  # noqa: F811
    """Another gate acts after this one has read the task: the first commit fails, and a better one is handed in."""
    bad, _ = handed_in(lab, github_runs, {"src/value.py": "def value():\n    return 8\n"})
    a, who, other, real, fired = lab.gate.task("T"), "human via claude", lab.new_gate(), Gate.task, []
    lab.gate.do(who, "submit", "T", run=a["run"], commit=bad)

    def task(self, name):
        t = real(self, name)
        if self.elsewhere and not fired:
            fired.append(other.advance("T")["state"])
            lab.push({"branch": "relay/T/a1"}, GOOD)
            other.do(who, "submit", "T", run=a["run"])
        return t
    monkeypatch.setattr(Gate, "task", task)
    seen = []
    answer = github_runs("human", "/relay advance T", "claude", between=lambda r: seen.append(r) or r)
    assert fired == ["failed"] and answer["state"] == "checked" and answer["commit"] != bad and json.loads(seen[0])["problems"] == []


def test_an_order_that_does_not_fit_its_ledger_is_not_carried_out(lab):  # noqa: F811
    lab.deliver()
    t, main = lab.gate.task("T"), lab.gate.fetch(MAIN)
    order = {"task": "T", "attempt": 1, "revision": 0, "commit": t["commit"], "main": main, "base": main, "ledger": lab.gate.fetch(LEDGER)}
    assert lab.gate.examine(order)[0] == []
    for k, v in {"commit": main, "revision": 1}.items():
        assert lab.gate.examine({**order, k: v})[0] == ["the order does not fit the ledger it names"]


def test_a_change_too_big_to_look_at_fails(lab):  # noqa: F811
    """Fourteen small git objects can unfold to 10^12 paths."""
    lab.open(paths=["src/"])
    a, g = lab.gate.do("claude", "claim", "T"), lab.gate
    main = g.fetch(MAIN)
    tree = g.git("mktree", stdin=f"100644 blob {g.git('hash-object', '-w', '--stdin', stdin=b'x')}\tf\n".encode())
    for _ in range(12):
        tree = g.git("mktree", stdin="".join(f"040000 tree {tree}\td{i}\n" for i in range(10)).encode())
    top = g.git("mktree", stdin=(g.git("ls-tree", main).replace(g.git("rev-parse", f"{main}:src"), tree) + "\n").encode())
    c = g.git("commit-tree", top, "-p", main, stdin=b"x")
    g.push(c, f"refs/heads/{a['branch']}", None)
    real = g.git_limited
    g.git_limited = lambda *k: real(*k, seconds=2)
    g.do("claude", "submit", "T", run=a["run"])
    t = g.advance("T")
    assert t["state"] == "failed" and t["evidence"]["problems"] == ["too many changes to look at"]
    assert real("log", "--format=%H", main, most=10) is None and len(real("log", "-1", "--format=%H", main)) == 41


# -- what the checks make of odd changes ---------------------------------------------------
@pytest.mark.parametrize("name", ["..", ".git", ".GIT", "."])
def test_no_path_leads_out_of_the_tree(lab, tmp_path, name):  # noqa: F811
    g = lab.gate
    blob = g.git("hash-object", "-w", "--stdin", stdin=b"x")
    inner = bytes.fromhex(blob)
    tree = g.git("hash-object", "-t", "tree", "-w", "--stdin", "--literally", stdin=b"100644 f\0" + inner)
    outer = g.git("hash-object", "-t", "tree", "-w", "--stdin", "--literally", stdin=b"40000 " + name.encode() + b"\0" + bytes.fromhex(tree))
    (tmp_path / "in").mkdir()
    with pytest.raises(ValueError, match="leads elsewhere"):
        checks.unpack(g, outer, tmp_path / "in")
    assert not (tmp_path / "f").exists()


def test_a_link_that_main_has_is_never_written_through(lab, tmp_path):  # noqa: F811
    g, out = lab.gate, tmp_path / "out"
    out.mkdir()
    lab.push({"branch": "x"}, {"src/more": f"->{out}"})
    tree = tmp_path / "tree"
    checks.unpack(g, g.fetch("refs/heads/x"), tree)
    assert (tree / "src/more").is_symlink()
    lab.push({"branch": "y"}, {"src/more/f.py": "x"})
    checks.unpack(g, g.fetch("refs/heads/y"), tree)
    assert (tree / "src/more/f.py").read_text() == "x" and not list(out.iterdir())
    (tree / "src/app.py").unlink()
    (tree / "src/app.py").symlink_to(out)
    checks.unpack(g, g.fetch(MAIN), tree)
    assert (tree / "src/app.py").read_text() == "x = 1\n" and not (tree / "src/app.py").is_symlink() and not list(out.iterdir())


@pytest.mark.parametrize("report", ['<?xml version="1.0" encoding="nope"?><a/>', "<a>", ""])
def test_a_broken_report_fails_the_change_and_lets_its_author_go_on(lab, report):  # noqa: F811
    a, _, t = lab.deliver({"src/value.py": BREAKS.format(report)})
    assert t["state"] == "failed" and t["evidence"]["problems"] == ["checks ended without a report"]
    c = lab.push(a, GOOD)
    lab.gate.do("claude", "submit", "T", run=a["run"])
    assert lab.gate.advance("T")["state"] == "checked" and lab.gate.task("T")["commit"] == c


def test_folders_too_deep_to_clean_up_do_not_stop_the_gate(lab):  # noqa: F811
    deep = "\nimport os\nc = os.getcwd()\nos.chdir(os.environ['HOME'])\nfor i in range(3000):\n    os.mkdir('d')\n    os.chdir('d')\nos.chdir(c)\n"
    assert lab.deliver({"src/value.py": GOOD["src/value.py"] + deep})[2]["state"] == "checked"


def test_a_name_no_disk_can_hold_fails_the_change(lab):  # noqa: F811
    lab.open(paths=["src/"])
    a, d = lab.gate.do("claude", "claim", "T"), lab.tmp / "long"
    sh("git", "clone", "-q", lab.origin, str(d))
    blob = sh("git", "hash-object", "-w", "src/app.py", cwd=d)
    sh("git", "update-index", "--add", "--cacheinfo", f"100644,{blob},src/{'x' * 300}.py", cwd=d)
    sh("git", "-c", "user.name=w", "-c", "user.email=w@localhost", "commit", "-qm", "x", cwd=d)
    sh("git", "push", "-q", "origin", f"HEAD:refs/heads/{a['branch']}", cwd=d)
    lab.gate.do("claude", "submit", "T", run=a["run"])
    t = lab.gate.advance("T")
    assert t["state"] == "failed" and t["evidence"]["problems"] == ["the checks could not be completed: OSError"]


# -- smaller ones ------------------------------------------------------------------------------------
def test_a_commit_handed_in_for_another_task_has_the_same_writers(lab):  # noqa: F811
    _, c, _ = lab.deliver(name="ONE", who="claude")
    lab.open("TWO")
    b = lab.gate.do("codex", "claim", "TWO")
    sh("git", "--git-dir", lab.origin, "branch", b["branch"], c)
    lab.gate.do("codex", "submit", "TWO", run=b["run"], commit=c)
    lab.gate.advance("TWO")
    lab.refused("claude", "review", "TWO", commit=c, verdict="accept", tasks={}, match="own work")


def test_a_long_task_can_still_be_claimed(lab):  # noqa: F811
    set_accounts(lab)
    say = lambda text: github.handle(lab.gate, comment("human", text, "claude"))  # noqa: E731
    say("/relay open T\n" + json.dumps({**TASK, "spec": "仕様" * 6000}))
    answer = say("/relay claim T")
    text = github.reply_text(1, answer)
    assert len(text) < 60_000 and answer["result"]["run"] in text and "relay-ledger" in text


def test_a_long_review_can_be_answered():
    many = {"problems": ["問題点" * 3900, *["x" * 900] * 300]}
    text = github.reply_text(1, {"ok": True, "result": {}, "state": "failed", "commit": None, "evidence": many})
    assert len(text) < 60_000 and "281 more" in text
    json.loads(text.split("```json\n")[1].split("\n```")[0])


@pytest.mark.parametrize("key", ["op", "task", "actor", "self"])
def test_arguments_can_not_replace_the_first_line(lab, key):  # noqa: F811
    set_accounts(lab)
    assert "first line" in github.handle(lab.gate, comment("human", "/relay open T\n" + json.dumps({**TASK, key: "x"}), "claude"))["refused"]


def test_the_policy_is_read_from_the_main_it_is_recorded_with(lab, monkeypatch):  # noqa: F811
    lab.open()
    a = lab.gate.do("claude", "claim", "T")
    lab.push(a, GOOD)
    lab.gate.do("claude", "submit", "T", run=a["run"])
    asked, real = [], type(lab.gate).policy
    monkeypatch.setattr(type(lab.gate), "policy", lambda self, main=None: asked.append(main) or real(self, main))
    _, order = lab.gate.look("T", lab.gate.task("T"), lab.gate.fetch(LEDGER))
    assert asked == [order["main"]]
