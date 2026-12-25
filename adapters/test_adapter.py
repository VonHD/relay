"""Runs adapter.py with the real provider CLIs against fake_model.py. No account is used.

Set RELAY_CODEX_BIN / RELAY_CLAUDE_BIN / RELAY_AGY_BIN if the CLIs are not on PATH.
"""
import base64, json, os, pathlib, shutil, signal, subprocess, sys, tempfile, time, unittest

import fake_model

HERE = pathlib.Path(__file__).resolve().parent


def b64(text):
    return base64.b64encode(text.encode()).decode()


class Base:
    provider = None
    # agy retries a refused request for about two minutes before giving up.
    limit = 200
    flags = []

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="relay-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.server = fake_model.start()
        self.addCleanup(self.server.shutdown)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.invalid")
        (self.repo / "src").mkdir()
        (self.repo / "src/a.txt").write_text("one\n")
        self.git("add", ".")
        self.git("commit", "-qm", "seed")
        self.base = self.git("rev-parse", "HEAD")
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.env = {"HOME": str(self.home), "PATH": os.environ["PATH"], "NO_PROXY": "127.0.0.1,localhost"}
        for name in ("RELAY_CODEX_BIN", "RELAY_CLAUDE_BIN", "RELAY_AGY_BIN", "HTTPS_PROXY", "SSL_CERT_FILE"):
            if name in os.environ:
                self.env[name] = os.environ[name]
        self.pass_env = []
        self.sign_in(f"http://127.0.0.1:{self.server.server_port}")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True, text=True).stdout.strip()

    def start(self, spec, role="author", **extra):
        task = {"task": "T1", "attempt": 1, "branch": "relay/T1/a1", "base": self.base, "spec": spec,
                "paths": ["src/"], "role": role, "timeout_s": 180, **({"commit": self.base} if role == "reviewer" else {}), **extra}
        (self.tmp / "assignment.json").write_text(json.dumps(task))
        flags = [f for name in self.pass_env for f in ("--pass-env", name)] + self.flags
        return subprocess.Popen([sys.executable, str(HERE / "adapter.py"), "--provider", self.provider, *flags,
                                 str(self.tmp / "assignment.json"), str(self.repo), str(self.tmp / "result.json")],
                                env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def finish(self, proc):
        out, _ = proc.communicate(timeout=self.limit)
        path = self.tmp / "result.json"
        self.assertTrue(path.exists(), out[-3000:])
        result = json.loads(path.read_text())
        self.assertEqual(result["provider"], self.provider)
        return result

    def run_task(self, spec, **kw):
        return self.finish(self.start(spec, **kw))

    def write(self, path, content="two\n", marker="FAKE_WRITE"):
        return f"{marker}:{b64(json.dumps({'path': path, 'content': content}))}:"

    def verdict(self, verdict="accept", commit=None, findings=()):
        return "FAKE_SAY:" + b64(json.dumps({"verdict": verdict, "commit": commit or self.base, "findings": list(findings)})) + ":"

    def test_author_change_is_committed_on_top_of_base(self):
        r = self.run_task("Change a. " + self.write("src/a.txt"))
        self.assertEqual(r["status"], "completed", r)
        self.assertEqual(self.git("rev-parse", "HEAD"), r["head_commit"])
        self.assertEqual(self.git("rev-parse", "HEAD^"), self.base)
        self.assertEqual(self.git("show", "HEAD:src/a.txt"), "two")
        self.assertTrue(r["session_id"])
        self.assertIsNone(r["verdict"])

    def test_change_outside_allowed_paths_is_not_committed(self):
        r = self.run_task("x " + self.write("other.txt"))
        self.assertEqual(r["status"], "failed", r)
        self.assertIn("other.txt", r["summary"])
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)

    def test_author_who_changes_nothing_has_not_completed(self):
        r = self.run_task("x FAKE_SAY:" + b64("All done, tests pass!") + ":")
        self.assertEqual(r["status"], "failed", r)
        self.assertIsNone(r["head_commit"])

    def test_reviewer_reject_carries_commit_and_findings(self):
        r = self.run_task(self.verdict("reject", findings=["bug in a"]), role="reviewer")
        self.assertEqual((r["status"], r["verdict"], r["commit"], r["findings"]), ("completed", "reject", self.base, ["bug in a"]), r)

    def test_reviewer_accept(self):
        r = self.run_task(self.verdict(), role="reviewer")
        self.assertEqual((r["status"], r["verdict"]), ("completed", "accept"), r)

    def test_verdict_for_another_commit_is_no_verdict(self):
        r = self.run_task(self.verdict(commit="0" * 40), role="reviewer")
        self.assertEqual((r["status"], r["verdict"]), ("failed", None), r)

    def test_reviewer_answer_without_verdict_is_no_verdict(self):
        r = self.run_task("FAKE_SAY:" + b64("Looks good to me") + ":", role="reviewer")
        self.assertEqual((r["status"], r["verdict"]), ("failed", None), r)

    def test_reviewer_cannot_leave_changes_and_still_give_a_verdict(self):
        r = self.run_task(self.write("src/a.txt", marker="FAKE_REVIEW_WRITE") + self.verdict(), role="reviewer")
        dirty = self.git("status", "--porcelain")
        self.assertFalse(dirty and r["verdict"], r)
        self.assertEqual(dirty, "", "the provider's read-only mode should have stopped the write")

    def test_quota_is_reported_as_quota(self):
        r = self.run_task("FAKE_QUOTA")
        self.assertEqual(r["status"], "quota", r)
        self.assertIn(r["resets_at"], (None, self.server.reset))

    def test_interrupted_work_resumes_in_the_same_session(self):
        proc = self.start("FAKE_SLOW " + self.write("src/a.txt"))
        self.assertTrue(self.server.slow.wait(60))
        time.sleep(1)
        proc.send_signal(signal.SIGTERM)
        first = self.finish(proc)
        self.assertEqual(first["status"], "interrupted", first)
        self.assertTrue(first["session_id"])
        second = self.run_task("FAKE_SLOW " + self.write("src/a.txt"), resume=first["session_id"])
        self.assertEqual(second["status"], "completed", second)
        self.assertEqual(second["session_id"], first["session_id"])

    def test_timeout(self):
        r = self.run_task("FAKE_SLOW", timeout_s=8)
        self.assertEqual(r["status"], "timeout", r)

    def test_not_signed_in(self):
        shutil.rmtree(self.home)
        self.home.mkdir()
        self.pass_env = []
        r = self.run_task("x", timeout_s=60)
        self.assertEqual(r["status"], "auth", r)
        self.assertEqual(self.server.calls, [])

    def test_correction_builds_on_the_earlier_commit_and_shows_the_agent_why(self):
        (self.repo / "src/a.txt").write_text("bad\n")
        self.git("commit", "-qam", "first try")
        first = self.git("rev-parse", "HEAD")
        r = self.run_task(self.write("src/a.txt", "bad\n") + self.write("src/a.txt", "good\n", "FAKE_FIX"),
                          previous={"ok": False, "problems": ["checks failed"]})
        self.assertEqual(r["status"], "completed", r)
        self.assertEqual(self.git("rev-parse", "HEAD^"), first)
        self.assertEqual(self.git("show", "HEAD:src/a.txt"), "good")

    def test_reviewer_at_the_wrong_commit_never_starts_the_agent(self):
        r = self.run_task("x", role="reviewer", commit="1" * 40)
        self.assertEqual(r["status"], "failed", r)
        self.assertEqual(self.server.calls, [])


def fake_chatgpt_login(home):
    """A made-up ChatGPT sign-in, worthless to anyone. Models are local; Codex may still offer it to chatgpt.com."""
    def part(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    claims = {"exp": int(time.time()) + 864000, "email": "t@example.invalid",
              "https://api.openai.com/auth": {"chatgpt_plan_type": "plus", "chatgpt_account_id": "acc"}}
    token = ".".join([part({"alg": "none"}), part(claims), "c2ln"])
    (home / ".codex").mkdir()
    (home / ".codex/auth.json").write_text(json.dumps({
        "auth_mode": "chatgpt", "OPENAI_API_KEY": None, "last_refresh": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "tokens": {"id_token": token, "access_token": token, "refresh_token": "x", "account_id": "acc"}}))


class Codex(Base, unittest.TestCase):
    provider = "codex"

    def sign_in(self, url):
        fake_chatgpt_login(self.home)
        (self.home / ".codex/config.toml").write_text(
            'model="mock"\nmodel_provider="mock"\n[model_providers.mock]\nname="mock"\n'
            f'base_url="{url}/v1"\nwire_api="responses"\nrequest_max_retries=0\nstream_max_retries=0\n')


class Claude(Base, unittest.TestCase):
    provider = "claude"

    def sign_in(self, url):
        self.env |= {"ANTHROPIC_BASE_URL": url, "CLAUDE_CODE_OAUTH_TOKEN": "fake", "CLAUDE_CODE_MAX_RETRIES": "0"}
        self.pass_env = ["ANTHROPIC_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_MAX_RETRIES"]


    def test_paid_api_key_is_refused_before_any_model_call(self):
        self.env["ANTHROPIC_API_KEY"] = "paid"
        self.pass_env.append("ANTHROPIC_API_KEY")
        r = self.run_task("x")
        self.assertEqual(r["status"], "auth", r)
        self.assertEqual(self.server.calls, [])


class Antigravity(Base, unittest.TestCase):
    provider = "antigravity"
    # Its subscription sign-in cannot be faked, so these tests use the Gemini key path.
    flags = ["--allow-api-key"]

    def test_paid_api_key_is_refused_before_any_model_call(self):
        self.flags = []
        r = self.run_task("x")
        self.assertEqual(r["status"], "auth", r)
        self.assertEqual(self.server.calls, [])

    def sign_in(self, url):
        conf = self.home / ".gemini/antigravity-cli"
        conf.mkdir(parents=True)
        (conf / "settings.json").write_text('{"modelProvider":"gemini"}')
        self.env |= {"GEMINI_API_KEY": "fake", "GOOGLE_GEMINI_BASE_URL": url}
        self.pass_env = ["GEMINI_API_KEY", "GOOGLE_GEMINI_BASE_URL"]


    def test_refused_read_is_reported_with_its_path(self):
        r = self.run_task("FAKE_READ:" + b64("/root/not-yours.txt") + ":", role="reviewer")
        self.assertEqual(r["status"], "failed", r)
        self.assertIn("/root/not-yours.txt", r["summary"])

    def test_reviewer_can_read_the_change(self):
        r = self.run_task("FAKE_READ:" + b64(str(self.repo / "src/a.txt")) + ":", role="reviewer")
        self.assertEqual((r["status"], r["verdict"]), ("completed", "accept"), r)

    def test_reviewer_stays_read_only_when_the_owner_allows_all_writes(self):
        conf = self.home / ".gemini/antigravity-cli/settings.json"
        conf.write_text('{"modelProvider":"gemini","permissions":{"allow":["write_file(*)"]}}')
        r = self.run_task(self.write("src/a.txt", marker="FAKE_REVIEW_WRITE") + self.verdict(), role="reviewer")
        self.assertFalse(self.git("status", "--porcelain") and r["verdict"], r)
        self.assertEqual(self.git("status", "--porcelain"), "")


class Isolation(Base, unittest.TestCase):
    """Uses a stub program in place of a CLI, to see exactly what the adapter hands over."""
    provider = "codex"

    def sign_in(self, url):
        pass

    def stub(self, script):
        path = self.tmp / "stub.sh"
        path.write_text("#!/bin/sh\n" + script)
        path.chmod(0o755)
        self.env["RELAY_CODEX_BIN"] = str(path)

    def test_paid_keys_and_other_secrets_are_not_passed_to_the_agent(self):
        self.stub(f"env >> {self.tmp}/seen.txt\necho Logged in using ChatGPT\n")
        self.env |= {"OPENAI_API_KEY": "paid", "ANTHROPIC_API_KEY": "paid", "GITHUB_TOKEN": "secret", "RELAY_GATE_KEY": "secret"}
        self.run_task("x")
        seen = (self.tmp / "seen.txt").read_text()
        self.assertNotIn("paid", seen)
        self.assertNotIn("secret", seen)

    def test_agent_that_plants_git_config_gets_nothing_run_or_committed(self):
        self.stub("test \"$1\" = login && { echo Logged in using ChatGPT; exit 0; }\n"
                  f"echo two > src/a.txt\ngit config core.fsmonitor 'touch {self.tmp}/pwned; true'\n"
                  """echo '{"type":"turn.completed","usage":{}}'\n""")
        r = self.run_task("x")
        self.assertEqual(r["status"], "failed", r)
        self.assertFalse((self.tmp / "pwned").exists())


# The shared behaviours need a real CLI, so the stub class keeps only its own tests.
for _name in [n for n in dir(Base) if n.startswith("test_")]:
    setattr(Isolation, _name, None)

if __name__ == "__main__":
    unittest.main()
