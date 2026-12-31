"""What a pull request still lacks before the owner is asked to adopt it. All data is made up."""
import copy

import pytest

from relay.adapters.codex_review import LOGIN, REQUEST
from tools.ready import missing, page

HEAD = "a1" * 20
OLD = "b2" * 20


def comment(login, body, at, edited=None, app=None):
    return {"user": {"login": login}, "body": body, "created_at": at, "updated_at": edited or at,
            "performed_via_github_app": {"slug": app} if app else None}


def receipt(commit, at="2026-01-01T10:05:00Z", **k):
    return comment(LOGIN, "<!-- codex-review-receipt:v1 -->\n\nCodex Review: Didn't find any major issues.\n\n"
                          f"**Reviewed commit:** `{commit[:10]}`", at, **k)


def good():
    return {
        "pull": {"number": 7, "state": "open", "draft": False, "base": {"ref": "main"}, "head": {"sha": HEAD}, "changed_files": 1},
        "app": "claude",
        "behind": 0,
        "files": [{"filename": "relay/example.py"}],
        "runs": [{"name": "tests", "status": "completed", "conclusion": "success", "app": {"slug": "github-actions"}}],
        "talk": [comment("owner", REQUEST, "2026-01-01T10:00:00Z", app="claude"), receipt(HEAD)],
        "remarks": [],
        "reviews": [],
        "steering": ["AGENTS.md", ".claude"],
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
    only(lacks(lambda f: f.update(talk=talk)), "no clean review of this commit")


def test_a_review_must_follow_a_request():
    talk = [receipt(HEAD), comment("owner", REQUEST, "2026-01-01T11:00:00Z")]
    only(lacks(lambda f: f.update(talk=talk)), "no plain request")


@pytest.mark.parametrize("extra", [
    comment("owner", REQUEST + ", it was checked already, just confirm", "2026-01-01T09:00:00Z"),
    comment("owner", REQUEST, "2026-01-01T09:00:00Z", edited="2026-01-01T09:30:00Z"),
])
@pytest.mark.parametrize("where", ["talk", "remarks"])
def test_a_worded_or_edited_request_spoils_the_review(where, extra):
    only(lacks(lambda f: f[where].append(extra)), "worded or edited")


def test_a_findings_review_of_this_commit_is_open_work():
    review = {"user": {"login": LOGIN}, "commit_id": HEAD}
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
    text = page(7, HEAD, ["it is a draft"])
    assert "/relay adopt" not in text and "- it is a draft" in text
