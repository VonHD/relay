"""Runs the project's checks on one commit. The code in it is not trusted.

On GitHub this happens on a machine of its own, with no key and no right to write (see the workflow). What
comes back is read as data. The commit it belongs to is never taken from there."""
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ACCEPTANCE = "relay_acceptance/test_acceptance.py"
NO_RESULT = "the checks ended without a result"


def reading(text):
    """Problems, number of tests and output, from the text that the checks sent. Anything unexpected is a failure."""
    try:
        r = json.loads(text)
        problems, tests, output = [str(p)[:300] for p in list(r["problems"])[:20]], int(r["tests"]), str(r["output"])[-3000:]
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return [NO_RESULT], 0, ""
    return problems, tests, output


def own_file(path, owner, limit=20_000_000):
    """What the code under test left in a plain file of its own."""
    with open(path, "rb", opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as f:
        s = os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_uid != owner or s.st_size > limit:
            raise ValueError("not a plain file of its own")
        return f.read(limit)


def unpack(gate, commit, tree, *paths):
    """Every file exactly as git stores it, whatever the change says about how to treat it."""
    rows = [r.split(b"\t", 1) for r in gate.git("ls-tree", "-r", "-z", "--full-tree", commit, "--", *paths, raw=True).split(b"\0") if r]
    files = [(*meta.decode().split(), os.fsdecode(name)) for meta, name in rows]
    files = sorted((f for f in files if f[1] == "blob"), key=lambda f: f[0] == "120000")       # links last, so that nothing is written through one
    data, at = gate.git("cat-file", "--batch", stdin="".join(f"{blob}\n" for _, _, blob, _ in files).encode(), raw=True), 0
    for mode, _, _, name in files:
        end = data.index(b"\n", at)
        size = int(data[at:end].split()[2])
        content, at = data[end + 1:end + 1 + size], end + size + 2
        if {"", ".", "..", ".git"} & set(name.lower().split("/")):
            raise ValueError("a path that leads elsewhere")
        target = Path(tree, name)
        for p in [*reversed(target.relative_to(tree).parents)][1:]:
            if (tree / p).is_symlink() or (tree / p).is_file():
                (tree / p).unlink()
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        target.unlink(missing_ok=True)
        if mode == "120000":
            target.symlink_to(os.fsdecode(content))
        else:
            target.write_bytes(content)
            target.chmod(0o755 if mode == "100755" else 0o644)


def run(gate, policy, t, base):
    """(problems, number of tests, output). Whatever goes wrong here counts against the commit, or it could block its task."""
    top = Path(tempfile.mkdtemp(prefix="relay-check-"))
    try:
        return attempt(gate, policy, t, base, top)
    except Exception as e:
        return [f"the checks could not be completed: {type(e).__name__}"], 0, ""
    finally:
        subprocess.run(["rm", "-rf", str(top)], capture_output=True)      # copes with folders too deep for Python


def attempt(gate, policy, t, base, top):
    top.chmod(0o711)                    # the code under test owns `home` and nothing else, so it can't replace what is read here
    home = top / "home"
    tree = home / "tree"
    tree.mkdir(parents=True)
    unpack(gate, t["commit"], tree)
    # Tests that main already has are restored, so a change cannot weaken them.
    protected = [p for p in policy["protected_tests"] if gate.git("ls-tree", base, p.rstrip("/"))]
    if protected:
        unpack(gate, base, tree, *protected)
    (tree / ACCEPTANCE).parent.mkdir(exist_ok=True)
    (tree / ACCEPTANCE).write_text(t["acceptance"])
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(home), "PYTHONPATH": str(tree / policy["check"]["pythonpath"]), "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
    drop = {}
    if os.geteuid() == 0:               # never run a candidate's code as root
        subprocess.run(["chown", "-R", "nobody", str(home)], check=True)
        drop = {"user": "nobody", "group": "nogroup", "extra_groups": []}
    cmd = [sys.executable if c == "python3" else c for c in policy["check"]["command"]] + [ACCEPTANCE, f"--junitxml={home}/report.xml"]
    with open(top / "output.txt", "w+b", opener=lambda path, flags: os.open(path, flags, 0o600)) as out:
        owner = home.stat().st_uid
        p = subprocess.Popen(cmd, cwd=tree, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True, **drop)
        try:
            code = p.wait(policy["check"]["timeout"])
        except subprocess.TimeoutExpired:
            code = None
        finally:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
        out.seek(max(0, out.seek(0, os.SEEK_END) - 12000))
        output = out.read().decode(errors="replace")
    if code is None:
        return ["checks timed out"], 0, output
    try:
        cases = list(ET.fromstring(own_file(home / "report.xml", owner)).iter("testcase"))
    except (OSError, ValueError, LookupError, ET.ParseError):
        return ["checks ended without a report"], 0, output
    ran = [c for c in cases if c.find("skipped") is None]
    accepted = [c for c in ran if c.get("classname", "").startswith("relay_acceptance.") and c.find("failure") is None and c.find("error") is None]
    problems = []
    if code:
        problems.append("checks failed")
    elif len(accepted) < t["min_tests"]:
        problems.append(f"only {len(accepted)} of at least {t['min_tests']} acceptance tests passed")
    return problems, len(ran), output
