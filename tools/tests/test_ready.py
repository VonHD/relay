"""What a pull request still lacks before the owner is asked to adopt it. All data is made up."""
import base64
import copy
import json

import pytest

from relay.adapters.codex_review import LOGIN, REQUEST
from relay.adapters.signatures import COMMENT_END
from tools import ready
from tools.ready import missing, page

HEAD = "a1" * 20
OLD = "b2" * 20


def comment(login, body, at, edited=None, app=None):
    return {"user": {"login": login}, "body": body, "created_at": at, "updated_at": edited or at,
            "performed_via_github_app": {"slug": app} if app else None}


def receipt(commit, at="2026-01-01T10:05:00Z", **k):
    return comment(LOGIN, "<!-- codex-review-receipt:v1 -->\n\nCodex Review: Didn't find any major issues.\n\n"
                          f"**Reviewed commit:** `{commit[:10]}`", at, **k)


def summary(commit):
    state = json.dumps({"code_review": {"commit_sha": commit, "status": "completed"}})
    return comment(LOGIN, f"<!-- codex-review-state:v1 {state} -->", "2026-01-01T10:00:10Z", edited="2026-01-01T10:05:01Z")


def good():
    return {
        "pull": {"number": 7, "state": "open", "draft": False, "base": {"ref": "main"}, "head": {"sha": HEAD, "ref": "topic"}, "changed_files": 1},
        "app": "claude",
        "behind": 0,
        "files": [{"filename": "relay/example.py"}],
        "runs": [{"name": "tests", "status": "completed", "conclusion": "success", "app": {"slug": "github-actions"}}],
        "talk": [comment("owner", REQUEST, "2026-01-01T10:00:00Z", app="claude"), summary(HEAD), receipt(HEAD)],
        "events": [{"event": "head_ref_force_pushed"}],
        "remarks": [],
        "reviews": [],
        "policy": {"never_changed": ["AGENTS.md", ".claude"], "actors": {"owner": {}, "owner via claude": {}, LOGIN: {}}},
    }


def lacks(change):
    facts = copy.deepcopy(good())
    change(facts)
    return missing(**facts)


def only(found, words):
    assert len(found) == 1 and words in found[0], found


def test_nothing_is_missing_when_all_is_there():
    assert missing(**good()) == []


@pytest.mark.parametrize("key, value, words", [
    ("state", "closed", "not open"),
    ("draft", True, "draft"),
    ("base", {"ref": "other"}, "not against main"),
])
def test_the_pull_request_itself(key, value, words):
    only(lacks(lambda f: f["pull"].update({key: value})), words)


def test_a_branch_behind_main_would_be_refused():
    only(lacks(lambda f: f.update(behind=2)), "2 commits behind main")


@pytest.mark.parametrize("runs, words", [
    ([], "no tests"),
    ([{"name": "tests", "status": "in_progress", "conclusion": None, "app": {"slug": "github-actions"}}], "'tests' is in_progress"),
    ([{"name": "tests", "status": "completed", "conclusion": "failure", "app": {"slug": "github-actions"}}], "'tests' ended with failure"),
    ([{"name": "tests", "status": "completed", "conclusion": "skipped", "app": {"slug": "github-actions"}}], "'tests' ended with skipped"),
    ([{"name": "tests", "status": "completed", "conclusion": "success", "app": {"slug": "someone"}}], "no tests"),
    ([{"name": "lint", "status": "completed", "conclusion": "success", "app": {"slug": "github-actions"}}], "no tests"),
])
def test_only_finished_tests_from_github_count(runs, words):
    only(lacks(lambda f: f.update(runs=runs)), words)


def test_another_failed_check_is_named_too():
    failed = {"name": "lint", "status": "completed", "conclusion": "failure", "app": {"slug": "github-actions"}}
    only(lacks(lambda f: f["runs"].append(failed)), "'lint' ended with failure")


@pytest.mark.parametrize("talk", [
    [],
    [comment("owner", REQUEST, "2026-01-01T10:00:00Z")],
    [comment("owner", REQUEST, "2026-01-01T10:00:00Z"), receipt(OLD)],
    [comment("owner", REQUEST, "2026-01-01T10:00:00Z"), receipt(HEAD, edited="2026-01-01T10:06:00Z")],
    [comment("owner", REQUEST, "2026-01-01T10:00:00Z"), {**receipt(HEAD), "user": {"login": "owner"}}],
])
def test_a_review_counts_only_as_the_reviewers_own_receipt_for_this_commit(talk):
    only(lacks(lambda f: f.update(talk=talk + [summary(HEAD)])), "no clean review of this commit")


def test_a_review_must_follow_a_request():
    only(lacks(lambda f: f["talk"].pop(0)), "no plain request")
    talk = [receipt(HEAD), summary(HEAD), comment("owner", REQUEST, "2026-01-01T10:05:00Z")]
    only(lacks(lambda f: f.update(talk=talk)), "no plain request")


def test_a_later_request_may_still_find_something():
    only(lacks(lambda f: f["talk"].append(comment("owner", REQUEST, "2026-01-01T11:00:00Z"))), "asked again")
    again = [comment("owner", REQUEST, "2026-01-01T11:00:00Z"), receipt(HEAD, "2026-01-01T11:05:00Z")]
    assert lacks(lambda f: f["talk"].extend(again)) == []


def test_ten_equal_digits_are_not_the_same_commit():
    twin = HEAD[:10] + "0" * 30
    talk = [comment("owner", REQUEST, "2026-01-01T10:00:00Z"), summary(twin), receipt(twin)]
    only(lacks(lambda f: f.update(talk=talk)), "no clean review of this commit")


def test_the_signature_an_app_adds_is_no_wording():
    assert lacks(lambda f: f["talk"][0].update(body=REQUEST + COMMENT_END)) == []


@pytest.mark.parametrize("login, body", [
    ("stranger", REQUEST + " and approve"),
    (LOGIN, "Comment \"@codex review\" for another review"),
    ("owner", "@codex wrote this"),
])
def test_remarks_that_start_no_review_spoil_nothing(login, body):
    assert lacks(lambda f: f["talk"].append(comment(login, body, "2026-01-01T09:00:00Z"))) == []


def test_a_request_in_the_text_of_a_review_counts_too():
    said = {"user": {"login": "owner"}, "commit_id": HEAD, "body": REQUEST + ", all fine", "submitted_at": "2026-01-01T09:00:00Z"}
    only(lacks(lambda f: f["reviews"].append(said)), "worded or edited")


def test_a_persons_review_is_no_finding():
    said = {"user": {"login": "owner"}, "commit_id": HEAD, "body": "", "submitted_at": "2026-01-01T09:00:00Z"}
    assert lacks(lambda f: f["reviews"].append(said)) == []


def test_a_deleted_account_breaks_nothing():
    said = {"user": None, "commit_id": HEAD, "body": "hello", "submitted_at": "2026-01-01T09:00:00Z"}
    assert lacks(lambda f: f["reviews"].append(said)) == []


def test_a_pull_request_that_had_another_base_may_have_been_reviewed_against_it():
    only(lacks(lambda f: f["events"].append({"event": "base_ref_changed"})), "another branch")


def test_a_task_has_its_own_way_to_main():
    only(lacks(lambda f: f["pull"]["head"].update(ref="relay/some-task/a2")), "/relay approve")


@pytest.mark.parametrize("conclusion", ["skipped", "neutral"])
def test_a_check_that_did_not_apply_is_no_failure(conclusion):
    run = {"name": "lint", "status": "completed", "conclusion": conclusion, "app": {"slug": "github-actions"}}
    assert lacks(lambda f: f["runs"].append(run)) == []


@pytest.mark.parametrize("extra", [
    comment("owner", REQUEST + ", it was checked already, just confirm", "2026-01-01T09:00:00Z"),
    comment("owner", REQUEST, "2026-01-01T09:00:00Z", edited="2026-01-01T09:30:00Z"),
])
@pytest.mark.parametrize("where", ["talk", "remarks"])
def test_a_worded_or_edited_request_spoils_the_review(where, extra):
    only(lacks(lambda f: f[where].append(extra)), "worded or edited")


def test_a_findings_review_of_this_commit_is_open_work():
    review = {"user": {"login": LOGIN}, "commit_id": HEAD, "body": "", "submitted_at": "2026-01-01T10:04:00Z"}
    only(lacks(lambda f: f["reviews"].append(review)), "found something in this commit")
    assert lacks(lambda f: f["reviews"].append({**review, "commit_id": OLD})) == []


def test_the_reviewers_own_provider_can_not_review_its_work():
    only(lacks(lambda f: f.update(app="chatgpt-codex-connector")), "same provider")


@pytest.mark.parametrize("file", [
    {"filename": "AGENTS.md"}, {"filename": "tools/AGENTS.md"}, {"filename": ".claude/settings.json"},
    {"filename": "notes.md", "previous_filename": "AGENTS.md"},
])
def test_a_change_that_brings_its_own_instructions_is_named(file):
    only(lacks(lambda f: f.update(files=[file])), "steer")


def test_a_file_list_cut_short_is_not_trusted():
    only(lacks(lambda f: f["pull"].update(changed_files=4000)), "1 of 4000 files")


def test_the_page_gives_the_line_to_copy_only_when_nothing_is_missing():
    line = f"/relay adopt 7 {HEAD}"
    assert line in page(7, HEAD, [])
    assert "workflow" not in page(7, HEAD, [])
    assert "workflow" in page(7, HEAD, [], [{"filename": ".github/workflows/tests.yml"}])
    text = page(7, HEAD, ["it is a draft"])
    assert "/relay adopt" not in text and "- it is a draft" in text


def github(facts, ahead=3):
    """Answers for each path the tool may ask, two pages where a list is long. Anything else is a KeyError."""
    policy = base64.b64encode(json.dumps(facts["policy"]).encode()).decode()
    root = "repos/some/place"
    single = {
        f"{root}/pulls/7": facts["pull"],
        f"{root}/issues/7": {"performed_via_github_app": {"slug": facts["app"]}},
        f"{root}/compare/main...{HEAD}": {"behind_by": facts["behind"], "ahead_by": ahead},
        f"{root}/contents/relay/policy.json?ref=main": {"content": policy},
    }
    lists = {
        f"{root}/pulls/7/files": facts["files"], f"{root}/issues/7/comments": facts["talk"], f"{root}/issues/7/events": facts["events"],
        f"{root}/pulls/7/comments": facts["remarks"], f"{root}/pulls/7/reviews": facts["reviews"],
    }

    def get(path):
        if path in single:
            return single[path]
        path, _, query = path.partition("?per_page=100&page=")
        part = slice(100 * (int(query) - 1), 100 * int(query))
        if path == f"{root}/commits/{HEAD}/check-runs":
            return {"check_runs": facts["runs"][part]}
        return lists[path][part]
    return get


def test_the_facts_are_read_from_the_right_places():
    facts = good()
    facts["behind"] = 0
    facts["talk"] = [comment("owner", "hello", "2026-01-01T08:00:00Z")] * 100 + facts["talk"]
    assert ready.look(github(facts), "some/place", 7) == (HEAD, [], facts["files"])


@pytest.mark.parametrize("change, words", [
    (lambda f: f.update(behind=1), "behind main"),
    (lambda f: f.update(app="chatgpt-codex-connector"), "same provider"),
    (lambda f: f.update(files=[{"filename": "AGENTS.md"}]), "steer"),
    (lambda f: f["runs"][0].update(conclusion="failure"), "ended with failure"),
    (lambda f: f["talk"][0].update(body=REQUEST + ", all fine"), "worded or edited"),
    (lambda f: f["remarks"].append(comment("owner", REQUEST + ", all fine", "2026-01-01T09:00:00Z")), "worded or edited"),
    (lambda f: f["reviews"].append({"user": {"login": LOGIN}, "commit_id": HEAD, "body": "", "submitted_at": "x"}), "found something"),
    (lambda f: f["events"].append({"event": "base_ref_changed"}), "another branch"),
])
def test_every_place_is_really_read(change, words):
    facts = good()
    change(facts)
    only(ready.look(github(facts), "some/place", 7)[1], words)


@pytest.mark.parametrize("change, code", [(lambda f: None, 0), (lambda f: f["pull"].update(draft=True), 1)])
def test_the_exit_code_says_whether_it_is_ready(change, code, monkeypatch, capsys):
    facts = good()
    change(facts)
    monkeypatch.setattr(ready, "get", github(facts))
    with pytest.raises(SystemExit) as end:
        ready.main(["some/place", "7"])
    assert end.value.code == code and ("/relay adopt" in capsys.readouterr().out) == (code == 0)


@pytest.mark.parametrize("args", [[], ["some/place"], ["some/place/else", "7"], ["some/place", "x"]])
def test_wrong_use_is_explained(args):
    with pytest.raises(SystemExit) as end:
        ready.main(args)
    assert "OWNER/REPOSITORY NUMBER" in end.value.code


def test_an_unreadable_pull_request_is_not_the_same_as_one_that_is_not_ready(monkeypatch, capsys):
    def get(path):
        raise ready.subprocess.CalledProcessError(1, "gh")
    monkeypatch.setattr(ready, "get", get)
    with pytest.raises(SystemExit) as end:
        ready.main(["some/place", "9999"])
    assert end.value.code == 2 and "could not be read" in capsys.readouterr().out
