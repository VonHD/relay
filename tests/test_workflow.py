"""The one line of the workflow that starts the gate. If it is wrong, nothing answers any more, so it is tried where the tests run."""
import re
import shutil
import subprocess

import pytest
from test_gate import ROOT

LINES = [x.strip() for x in (ROOT / ".github/workflows/relay.yml").read_text().splitlines()]
START = next(x for x in LINES if x.endswith("python3 -m relay.github /root/relay/event.json"))


@pytest.mark.skipif(not shutil.which("sudo") or subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode != 0, reason="needs sudo without a password")
def test_the_gate_starts_as_root_with_everything_it_reads():
    names = re.findall(r"[A-Z_]+", START.split("--preserve-env=")[1].split()[0])
    source = (ROOT / "relay/github.py").read_text()
    assert {"GITHUB_TOKEN", "GIT_SSH_COMMAND", *re.findall(r'os\.environ(?:\.get\(|\.pop\(|\[)"(RELAY_\w+)"', source)} <= set(names)
    show = START.replace("-m relay.github /root/relay/event.json", "-c 'import os; print(os.geteuid(), *(os.environ.get(n) for n in \"" + " ".join(names) + "\".split()))'")
    out = subprocess.run(["bash", "-c", show], env={"PATH": "/usr/local/bin:/usr/bin:/bin", **{n: f"value-of-{n}" for n in names}}, capture_output=True, text=True)
    assert out.stdout.split() == ["0", *(f"value-of-{n}" for n in names)], out.stderr
