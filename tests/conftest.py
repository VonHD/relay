"""Temporary: report what `nobody` may change on GitHub's machine, and what could load it."""
import os
import shutil
import subprocess


def pytest_terminal_summary(terminalreporter):
    loose = [f"{p}={os.stat(p).st_mode & 0o7777:o}" for p in ("/usr/local/bin", "/usr/local/sbin", "/usr/local/lib", "/usr/local/share", "/usr/share", "/usr/share/git-core/templates", "/opt", "/etc", "/etc/profile.d", "/usr/lib", "/usr/bin") if os.path.exists(p)]
    find = subprocess.run("sudo find /usr /etc /opt /var /home /root -xdev \\( -type d -o -type f \\) -perm -o+w ! -perm -1000 -printf '%h\\n' 2>/dev/null | cut -d/ -f1-5 | sort | uniq -c | sort -rn | head -40", shell=True, capture_output=True, text=True).stdout
    sudo = subprocess.run("sudo sh -c 'echo $PATH; command -v git python3 ssh; git config --system -l; cat /proc/sys/kernel/yama/ptrace_scope; stat -c %a /home/runner /home/runner/work'", shell=True, capture_output=True, text=True).stdout
    path = subprocess.run("sudo python3 -c 'import sys,pytest; print(sys.path, pytest.__file__)'", shell=True, capture_output=True, text=True).stdout
    for title, text in (("modes", " ".join(loose)), ("writable", " ; ".join(find.split("\n"))), ("root", sudo.replace("\n", " ; ")), ("python", path), ("git", str(shutil.which("git")))):
        terminalreporter.write_line(f"\n::notice title={title}::{text[:3500]}")
