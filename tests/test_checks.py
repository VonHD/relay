"""What code under test can leave where the checks read, and how files are unpacked.

The gate once ran these checks beside its key, and this code could have reached it. They now run on a machine without one."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_gate import lab, sh  # noqa: F401

from relay import checks
from relay.gate import LEDGER, MAIN

pytestmark = pytest.mark.skipif(os.geteuid() != 0, reason="the gate only drops its rights as root")
SECRET = "SYNTHETIC-KEY"
VALUE = "\ndef value():\n    return 7\n"


@pytest.fixture
def key():
    folder = Path("/root/relay_synthetic")
    folder.mkdir(mode=0o700, exist_ok=True)
    (folder / "report.xml").write_text(f"<testsuites><testcase classname='{SECRET}'/></testsuites>")
    (folder / "output.txt").write_text(SECRET)
    yield folder
    for f in folder.iterdir():
        f.unlink()
    folder.rmdir()


@pytest.mark.parametrize("code", [
    "for d in ('.', '..'):\n    p = os.path.join(home, d, 'output.txt')\n    try:\n        os.path.lexists(p) and os.unlink(p)\n        os.symlink('/root/relay_synthetic/output.txt', p)\n    except OSError:\n        pass\n",
    "try:\n    os.rename(home, home + '-old'); os.symlink('/root/relay_synthetic', home)\nexcept OSError:\n    pass\n",
    "try:\n    top = os.path.dirname(home); os.rename(top, top + '-old'); os.symlink('/root/relay_synthetic', top)\nexcept OSError:\n    pass\n",
    "import atexit\ndef swap():\n    p = os.path.join(home, 'report.xml'); os.path.lexists(p) and os.unlink(p); os.symlink('/root/relay_synthetic/report.xml', p)\natexit.register(swap)\n",
    "import atexit\ndef swap():\n    p = os.path.join(home, 'report.xml'); os.path.lexists(p) and os.unlink(p)\n    try:\n        os.link('/root/relay_synthetic/report.xml', p)\n    except OSError:\n        pass\natexit.register(swap)\n"])
def test_code_under_test_cannot_make_the_gate_read_a_file_for_it(lab, key, code):  # noqa: F811
    _, _, t = lab.deliver({"src/value.py": "import os\nhome = os.environ['HOME']\n" + code + VALUE})
    ledger = lab.gate.git("show", f"{lab.gate.fetch(LEDGER)}:tasks/T.json")
    assert SECRET not in ledger, t


def test_a_report_that_blocks_is_no_report(lab):  # noqa: F811
    lab.set_policy(check={"timeout": 20})
    code = "import os, atexit\ndef swap():\n    p = os.path.join(os.environ['HOME'], 'report.xml')\n    os.path.exists(p) and os.unlink(p)\n    os.mkfifo(p)\natexit.register(swap)\n" + VALUE
    lab.open()
    a = lab.gate.do("claude", "claim", "T")
    lab.push(a, {"src/value.py": code})
    lab.gate.do("claude", "submit", "T", run=a["run"])
    r = subprocess.run([sys.executable, "-m", "relay", "--remote", lab.origin, "--dir", str(lab.tmp / "g.git"), "advance", "T"], timeout=60, capture_output=True, text=True)
    assert "without a report" in r.stdout, r.stderr


def test_files_are_unpacked_as_git_stores_them(lab, tmp_path):  # noqa: F811
    """Attributes in a change could otherwise rewrite main's tests on their way to the disk, or start a program."""
    d = tmp_path / "raw"
    sh("git", "clone", "-q", lab.origin, str(d))
    text = "keep = 'José'\r\n$Id$\n".encode()
    for name, data in {"tests/.gitattributes": b"* working-tree-encoding=ASCII//TRANSLIT ident eol=lf filter=no\n", "tests/a b.py": text}.items():
        (d / "t").write_bytes(data)
        blob = sh("git", "hash-object", "-w", "--no-filters", "t", cwd=d)
        sh("git", "update-index", "--add", "--cacheinfo", f"100755,{blob},{name}", cwd=d)
    sh("git", "-c", "user.name=w", "-c", "user.email=w@localhost", "commit", "-qm", "x", cwd=d)
    sh("git", "push", "-q", "origin", "HEAD:main", cwd=d)
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "tests").write_text("a file where main has a folder")
    (tree / "src/app.py").mkdir(parents=True)
    checks.unpack(lab.gate, lab.gate.fetch(MAIN), tree)
    assert (tree / "tests/a b.py").read_bytes() == text and os.access(tree / "tests/a b.py", os.X_OK) and (tree / "src/app.py").read_text() == "x = 1\n"


def test_only_a_plain_file_of_its_own_is_read(tmp_path):
    f, me = tmp_path / "f", os.getuid()
    f.write_text("1234")
    assert checks.own_file(f, me) == b"1234" and checks.own_file(f, me, limit=4) == b"1234"
    (tmp_path / "link").symlink_to(f)
    os.mkfifo(tmp_path / "pipe")
    for path, owner, limit in ((f, me + 1, 9), (f, me, 3), (tmp_path / "link", me, 9), (tmp_path / "pipe", me, 9), (tmp_path, me, 9)):
        with pytest.raises((OSError, ValueError)):
            checks.own_file(path, owner, limit)
