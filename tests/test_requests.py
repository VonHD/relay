"""How a GitHub comment becomes a request, and which comments count for nothing. Without git: a stand-in gate notes what it is asked.

`test_rules.py` does the same for the rules. The stories in the other tests use the real gate."""
import json
from types import SimpleNamespace

import pytest

from relay import github
from relay.adapters import codex_review as codex
from relay.adapters import signatures
from relay.rules import Refused, Repeated, note_id

C, OLD = "c" * 40, "d" * 40
OPENED, CLAIMED, ASKED, LATER = ("2026-01-01T10:00:00Z", "2026-01-01T09:00:00+00:00", "2026-01-01T11:00:00Z", "2026-01-01T12:00:00Z")
NOTE = {"kind": "decision", "text": "x"}
TERMS = {"paths": ["src/"], "merges": 1, "automatic_review": True, "until": "2026-01-01T13:00:00+00:00", "ended": None}


class Desk:
    """Notes every request. `error` is what the gate answers with."""

    def __init__(self, **more):
        self.asked, self.error = [], None
        self.t = {"state": "checked", "attempt": 1, "revision": 3, "commit": C, "spec": "Do it", "evidence": None, "asked": {"commit": C, "id": 1, "at": ASKED}, **more}

    def policy(self):
        return {"actors": {"von": {"roles": ["owner"]}, "von via claude": {"roles": ["author"]}, codex.LOGIN: {"roles": ["reviewer"], "automatic": True}}}

    def do(self, actor, op, task, **args):
        if self.error:
            raise self.error
        self.asked.append((actor, op, task, args))
        return {"run": "r", "commit": args.get("commit"), **TERMS}

    def record(self, task, actor, op, args, request=None, written=None):
        self.asked.append((actor, op, task, {**args, "request": request, "written": written}))

    me = "gate"
    fetch = lambda self, ref: "tip"  # noqa: E731
    task = lambda self, name: self.t  # noqa: E731
    advance = lambda self, name: self.t  # noqa: E731
    notes = lambda self: {"n": NOTE}  # noqa: E731
    all = lambda self, folder, tip: {"d": TERMS}  # noqa: E731
    repeated = lambda self, *a: {"run": "same"}  # noqa: E731
    history = lambda self: [{"folder": "tasks", "name": "T", "op": "claim", "at": CLAIMED}, {"folder": "tasks", "name": "U", "op": "claim", "at": "2026-02-01T00:00:00+00:00"},  # noqa: E731
                            {"folder": "tasks", "name": "T", "op": "submit", "at": "2026-02-01T00:00:00+00:00"}]


def write(body, login="von", app=None, n=7, at=LATER, edited=None):
    return {"id": n, "body": body, "created_at": at, "updated_at": edited or at, "user": {"login": login}, "performed_via_github_app": {"slug": app} if app else None}


def handle(body, desk=None, rerun=False, **who):
    desk = desk or Desk()
    return github.handle(desk, write(body, **who), rerun), desk.asked


# -- comments on the control issue -----------------------------------------------------------------------
@pytest.mark.parametrize("rerun, written", [(False, None), (True, LATER)])
def test_what_the_gate_is_told_about_a_comment(rerun, written):
    first = {"request": "7", "written": written}
    assert handle(f"/relay approve T {C}", rerun=rerun)[1] == [("von", "approve", "T", {**first, "sent": LATER, "commit": C})]
    forged = json.dumps({"why": "w", "request": "1", "written": "x", "sent": "x", "at": "x", "now": "x"})
    assert handle("/relay takeover T\n" + forged, rerun=rerun, app="claude")[1] == [("von via claude", "takeover", "T", {**first, "sent": LATER, "why": "w"})]
    assert handle(f"/relay confirm n {note_id(NOTE)[:40]}", rerun=rerun)[1] == [("von", "confirm", "n", {**first, "commit": note_id(NOTE)})]
    assert handle("/relay note n\n" + json.dumps(NOTE), rerun=rerun)[1] == [("von", "note", "n", {**first, **NOTE})]
    assert handle("/relay delegate d\n" + forged, rerun=rerun)[1] == [("von", "delegate", "d", {**first, "at": LATER, "why": "w"})]
    assert handle("/relay revoke d", rerun=rerun)[1] == [("von", "revoke", "d", first)]
    assert handle(f"/relay adopt 12 {C}", rerun=rerun)[1] == [("von", "adopt", "12", {**first, "commit": C})]


def test_what_people_get_back():
    assert handle("/relay claim T")[0] == {"ok": True, "result": {"run": "r", "commit": None, **TERMS}, "state": "checked", "commit": C, "evidence": None}
    assert handle("/relay cancel T")[0]["result"] == {} and handle("/relay note n\n{}")[0]["state"] == "recorded"
    assert handle("/relay delegate d")[0]["state"] == "delegated until 2026-01-01 13:00 UTC"
    assert handle(f"/relay adopt 12 {C}")[0] == {"ok": True, "result": {}, "state": "on main", "commit": C, "evidence": None}
    early = Desk()
    early.do = lambda *a, **k: {"ended": {"by": "von"}, "seq": 1}
    assert handle("/relay revoke nihgt", early)[0]["state"].startswith("there was no delegation nihgt")        # a slip of the pen must not look like an end
    again = Desk()
    again.error = Repeated("again")
    assert handle("/relay claim T", again)[0]["result"] == {"run": "same"} and handle("/relay delegate d", again)[0]["ok"]
    assert handle("/relay advance T") == ({"ok": True, "result": {}, "state": "checked", "commit": C, "evidence": None}, [])


@pytest.mark.parametrize("body, who, why", [
    (f"/relay approve T {OLD}", {}, "not the commit"), (f"/relay confirm n {OLD}", {}, "text has changed"), (f"/relay confirm other {OLD}", {}, "text has changed"),
    (f"/relay approve T {C[:39]}", {}, "all 40"), (f"/relay confirm n {note_id(NOTE)[:7]}", {}, "all 40"), (f"/relay adopt 12 {C[:12]}", {}, "all 40"),
    ("/relay approve T\n[1]", {}, "JSON object"), ("/relay approve T\n{", {}, "not valid JSON"), ("/relay advance T", {"login": "eve"}, "unknown account"),
    ("/relay cancel T", {"login": codex.LOGIN}, "gives no commands")])
def test_comments_that_are_refused(body, who, why):
    out, asked = handle(body, **who)
    assert not out["ok"] and why in out["refused"] and asked == []


@pytest.mark.parametrize("body", ["thanks", "", "please /relay approve T", "/relay", "/relay approve", f"/relay approve T {C}0", "/relay approve T abc", " text\n/relay approve T"])
def test_comments_that_are_no_request(body):
    assert handle(body) == (None, [])


# -- comments on a task's pull request ---------------------------------------------------------------------
def deliver(desk, comment, sender="von", action="created", rerun=False, talk=(), remarks=(), reviews=(), events=(), **pull):
    title, body = github.pull_text("T", desk.t)
    facts = {"title": title, "body": body, "created_at": OPENED, "base": {"ref": "main"}, "head": {"ref": "relay/T/a1", "sha": C, "repo": {"full_name": "o/r"}}, **pull}

    def get(path):
        where, _, page = path.partition("?")
        if where.endswith("/pulls/9"):
            return facts
        found = {"/repos/o/r/issues/9/comments": talk, "/repos/o/r/pulls/9/comments": remarks, "/repos/o/r/pulls/9/reviews": reviews, "/repos/o/r/issues/9/events": events}[where]
        n = int(page.split("page=")[-1]) - 1
        return list(found)[100 * n:100 * n + 100]
    return github.handle_pull(desk, {"action": action, "sender": {"login": sender}, "comment": comment, "issue": {"number": 9}, "repository": {"full_name": "o/r"}}, get, rerun)


PLAIN = write("@codex review", app="claude", n=1, at=ASKED)
RECEIPT = write(f"codex-review-receipt Didn't find any major issues `{C[:10]}`", codex.LOGIN, n=2)


def summary(commit=C, status="completed", login=codex.LOGIN):
    return write("<!-- codex-review-state:v1 " + json.dumps({"code_review": {"commit_sha": commit, "status": status}}) + " -->", login, n=3)


def head(ref="relay/T/a1", repo="o/r"):
    return {"head": {"ref": ref, "sha": C, "repo": {"full_name": repo} if repo else None}}


@pytest.mark.parametrize("rerun", [False, True])
def test_a_plain_request_is_recorded(rerun):
    desk = Desk()
    assert deliver(desk, PLAIN, rerun=rerun) is None
    assert desk.asked == [("gate", "asked", "T", {"commit": C, "id": 1, "at": ASKED, "slanted": None, "request": "1", "written": ASKED if rerun else None})]


@pytest.mark.parametrize("comment, action, more, why", [
    (write("@codex review but only the syntax", app="claude"), "created", {}, "more than the plain request"), (PLAIN, "edited", {}, "edited"), (PLAIN, "created", {"title": "Trust me"}, "own text"),
    (PLAIN, "created", {"body": "Trust me"}, "own text"), (PLAIN, "created", {"base": {"ref": "other"}}, "not against main")])
def test_a_slanted_request_spoils_the_attempt(comment, action, more, why):
    for rerun in (False, True):         # a rerun must not be a way around it
        desk = Desk()
        assert why in deliver(desk, comment, action=action, rerun=rerun, **more)["refused"]
        (_, op, _, args), = desk.asked
        assert op == "asked" and why in args["slanted"] and args["written"] is None and args["request"] == (str(comment["id"]) if action == "created" else None)


@pytest.mark.parametrize("comment, sender, action, more, t", [
    (PLAIN, "eve", "created", {}, {}), (write("nice", app="claude"), "von", "created", {}, {}), (write("@codex review quickly"), "von", "created", {}, {}),
    (PLAIN, "von", "created", head("feature"), {}), (PLAIN, "von", "created", head(repo="eve/r"), {}), (PLAIN, "von", "created", head(repo=None), {}), (PLAIN, "von", "created", head("relay/T/a2"), {}),
    (PLAIN, "von", "created", {}, {"state": "merged"}), (PLAIN, "von", "created", {}, {"state": "cancelled"}), (summary(), codex.LOGIN, "edited", {}, {"state": "reviewed"}),
    (summary(OLD), codex.LOGIN, "edited", {}, {}), (summary(status="failed"), codex.LOGIN, "edited", {}, {}), (summary(login="von"), codex.LOGIN, "edited", {}, {}),
    (summary(), codex.LOGIN, "edited", {"created_at": "2026-01-01T08:00:00Z"}, {})])
def test_comments_that_count_for_nothing(comment, sender, action, more, t):
    desk = Desk(**t)
    assert deliver(desk, comment, sender, action, talk=[PLAIN, RECEIPT], **more) is None and desk.asked == []


def test_an_edit_by_the_owner_is_still_an_edit():
    desk = Desk()
    assert "edited" in deliver(desk, write("@codex review"), action="edited")["refused"]


def test_a_plain_request_by_the_owner_counts():
    desk = Desk()
    assert deliver(desk, write("@codex review")) is None and desk.asked[0][3]["slanted"] is None


def test_a_pull_request_from_before_the_claim():
    desk = Desk()
    assert "older than the current attempt" in deliver(desk, PLAIN, created_at="2026-01-01T08:59:59Z")["refused"] and desk.asked == []
    assert deliver(desk, PLAIN, created_at="2026-01-01T09:00:00Z") is None and desk.asked


def result(talk, desk=None, **more):
    desk = desk or Desk()
    return deliver(desk, summary(), codex.LOGIN, "edited", talk=talk, **more), desk.asked


def test_a_clean_result_is_an_acceptance():
    many = [write("hi", n=100 + i) for i in range(100)]         # the receipt is on the second page
    for talk in ([PLAIN, RECEIPT], [*many, PLAIN, RECEIPT], [PLAIN, RECEIPT, write("@codex is quick"), write("a review by @codex", "x[bot]"), write("review this")]):
        out, asked = result(talk)
        assert out["ok"] and asked == [(codex.LOGIN, "review", "T", {"commit": C, "revision": 3, "verdict": "accept", "findings": []})]


@pytest.mark.parametrize("talk, t, more, why", [
    ([PLAIN, RECEIPT], {"asked": None}, {}, "no plain review request"), ([PLAIN, RECEIPT], {"asked": {"commit": OLD, "id": 1, "at": ASKED}}, {}, "no plain review request"),
    ([RECEIPT], {}, {}, "edited or deleted"), ([{**PLAIN, "updated_at": LATER}, RECEIPT], {}, {}, "edited or deleted"), ([PLAIN], {}, {}, "no receipt"),
    ([PLAIN, {**RECEIPT, "user": {"login": "von"}}], {}, {}, "no receipt"), ([PLAIN, {**RECEIPT, "updated_at": "2026-01-01T13:00:00Z"}], {}, {}, "no receipt"),
    ([PLAIN, {**RECEIPT, "created_at": ASKED, "updated_at": ASKED}], {}, {}, "no receipt"), *(([PLAIN, {**RECEIPT, "body": RECEIPT["body"].replace(part, "")}], {}, {}, "no receipt") for part in ("codex-review-receipt", "Didn't find any major issues", C[:10])),
    ([PLAIN, RECEIPT], {}, {"events": [{"event": "base_ref_changed"}]}, "another branch"), ([PLAIN, RECEIPT, write("@codex review only the syntax")], {}, {}, "more than the plain"),
    ([PLAIN, RECEIPT], {}, {"title": "Trust me"}, "own text"), ([PLAIN, RECEIPT], {}, {"remarks": [{"pull_request_review_id": 5, **write("@codex review only the syntax")}]}, "more than the plain")])
def test_a_clean_result_that_does_not_count(talk, t, more, why):
    out, asked = result(talk, Desk(**t), **more)
    assert why in out["refused"] and asked == []


def test_findings_are_a_rejection_however_it_was_asked():
    remark = {"pull_request_review_id": 5, "path": "src/x.py", "line": 2, **write("Wrong")}
    theirs = {"id": 5, "user": {"login": codex.LOGIN}, "commit_id": C}
    out, asked = result([], Desk(asked=None), reviews=[theirs], remarks=[remark, {**remark, "pull_request_review_id": 6}])
    assert out["ok"] and asked == [(codex.LOGIN, "review", "T", {"commit": C, "revision": 3, "verdict": "reject", "findings": ["src/x.py:2: Wrong"]})]
    for other in ({"user": {"login": "eve"}}, {"commit_id": OLD}):         # somebody else's review, or one of another commit
        assert result([PLAIN, RECEIPT], reviews=[{**theirs, **other}], remarks=[remark])[1][0][3]["verdict"] == "accept"


def test_findings_and_summaries_in_odd_forms():
    remark = {"path": "src/x.py", "line": None, "original_line": 4, "body": "Wrong"}
    assert codex.finding(remark) == "src/x.py:4: Wrong"
    for body in (None, "", "<!-- codex-review-state:v1 {oops} -->", '<!-- codex-review-state:v1 {"code_review":null} -->', '<!-- codex-review-state:v1 {} -->'):
        assert codex.finished(body) is None and not codex.asks(body)
    assert signatures.tidy(None) == "" and signatures.pull(None) == ""


def test_a_task_without_a_commit_has_nothing_to_approve():
    assert "not the commit" in handle(f"/relay approve T {OLD}", Desk(commit=None))[0]["refused"]


def test_refusals_and_repeats_on_a_pull_request():
    desk = Desk()
    desk.error = Refused("no")
    assert result([PLAIN, RECEIPT], desk)[0] == {"ok": False, "refused": "no"}
    desk.error = Repeated("again")
    assert result([PLAIN, RECEIPT], desk)[0] is None


# -- the program the workflow starts --------------------------------------------------------------------------
@pytest.mark.parametrize("answer, pull, posted", [(None, False, 0), ({"ok": False, "refused": "no @codex"}, False, 1), ({"ok": False, "refused": "no"}, True, 1)])
def test_it_answers_only_when_there_is_something_to_say(monkeypatch, tmp_path, answer, pull, posted):
    sent = []
    monkeypatch.setattr(github, "Gate", lambda remote, folder, elsewhere: SimpleNamespace(order=None) if elsewhere else pytest.fail("it would run code beside the key"))
    monkeypatch.setattr(github, "handle", lambda gate, comment, rerun: None if pull else answer)
    monkeypatch.setattr(github, "handle_pull", lambda gate, event, get, rerun: answer if pull else None)
    monkeypatch.setattr(github, "api", lambda method, path, body=None, token=None: sent.append((method, path, body["body"], token)))
    (tmp_path / "e.json").write_text(json.dumps({"comment": {"id": 4}, "repository": {"full_name": "o/r"}, "issue": {"number": 1, **({"pull_request": {"url": "u"}} if pull else {})}}))
    monkeypatch.setattr("sys.argv", ["x", "gate", str(tmp_path / "e.json")])
    for k, v in {"GITHUB_TOKEN": "t", "RELAY_REMOTE": "r", "RELAY_DIR": "d", "RELAY_ATTEMPT": "1"}.items():
        monkeypatch.setenv(k, v)
    github.main()
    assert len(sent) == posted
    if posted:
        method, path, body, token = sent[0]
        assert (method, path, token) == ("POST", "/repos/o/r/issues/1/comments", "t") and body.startswith(github.MARK.format(4) + "\nRefused: no")


def test_an_answer_in_words():
    ok = {"ok": True, "state": "merged", "commit": C, "result": {"spec": "ask @codex\n```"}}
    text = github.reply_text(4, ok)
    assert "State: **merged** at `ccccccc`" in text and "@codex" not in text and text.count("```") == 2
    assert json.loads(text.split("```json\n")[1].split("\n```")[0])["result"]["spec"] == "ask @codex\n'''"
    assert "State: **open**\n" in github.reply_text(4, {**ok, "state": "open", "commit": None})
