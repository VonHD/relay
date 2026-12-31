"""Say what a pull request still lacks before the owner is asked to put it on main with `/relay adopt`.

`adopt` judges nothing: the owner's comment is the whole authority. So whoever asks for that comment should
first look whether tests and another provider's review exist for that exact commit. This only reads.
"""
import base64
import json
import re
import subprocess
import sys

from relay.adapters import codex_review as automatic
from relay.adapters import signatures
from relay.github import BRANCH

TESTS, RUNNER = "tests", "github-actions"
OWN_APP = automatic.LOGIN.removesuffix("[bot]")


def missing(pull, app, behind, files, runs, talk, remarks, reviews, events, policy):
    """Everything that speaks against asking the owner, as sentences. The arguments are GitHub's own answers."""
    commit, out = pull["head"]["sha"], []
    if pull["state"] != "open":
        out.append("the pull request is not open")
    if pull["draft"]:
        out.append("it is a draft")
    if pull["base"]["ref"] != "main":
        out.append("it is not against main")
    if behind:
        out.append(f"it is {behind} commits behind main, so the gate would refuse it")
    if BRANCH.fullmatch(pull["head"]["ref"]):
        out.append("it belongs to a task, which goes to main through `/relay approve` and not through `adopt`")
    if any(e["event"] == "base_ref_changed" for e in events):
        out.append("it was pointed at another branch at some time, so the reviewer may have seen a different change")
    people = {a.split(" via ")[0] for a in policy["actors"]}
    said = talk + remarks + [{**r, "created_at": r["submitted_at"], "updated_at": r["submitted_at"]} for r in reviews if r.get("submitted_at")]
    asked = [c for c in said if automatic.asks(c["body"]) and "review" in c["body"].lower() and login(c) in people - {automatic.LOGIN}]
    return out + tests(runs) + steers(pull, files, policy["never_changed"]) + review(commit, app, talk, asked, reviews)


def login(item):
    return (item["user"] or {}).get("login")


def tests(runs):
    out = []
    if not any(r["name"] == TESTS and r["app"]["slug"] == RUNNER for r in runs):
        out.append("no tests ran on GitHub for this commit")
    for r in runs:
        if r["status"] != "completed":
            out.append(f"the check {r['name']!r} is {r['status']}")
        elif r["conclusion"] != "success" and (r["name"] == TESTS or r["conclusion"] not in ("skipped", "neutral")):
            out.append(f"the check {r['name']!r} ended with {r['conclusion']}")
    return out


def steers(pull, files, steering):
    """A reviewer reads instructions from the change itself, and then its silence is worth nothing."""
    if len(files) != pull["changed_files"]:
        return [f"GitHub listed only {len(files)} of {pull['changed_files']} files, so read the change yourself"]
    names = [n for f in files for n in (f["filename"], f.get("previous_filename")) if n]
    return [f"it changes {n!r}, which can steer the reviewer or the tests" for n in names if set(n.split("/")) & set(steering)]


def unedited(comment):
    return comment["updated_at"] == comment["created_at"]


def review(commit, app, talk, asked, reviews):
    out = []
    if app == OWN_APP:
        out.append("the reviewer is from the same provider as the pull request, so another one must review it")
    if any(login(r) == automatic.LOGIN and r["commit_id"] == commit for r in reviews):
        out.append("the reviewer found something in this commit")
    for c in asked:
        if signatures.comment(c["body"]) != automatic.REQUEST or not unedited(c):
            out.append(f"a review request by {login(c)} was worded or edited, so it may have steered the reviewer; only a new pull request helps")
    receipts = [c["created_at"] for c in talk if login(c) == automatic.LOGIN and unedited(c) and automatic.clean(c["body"], commit)]
    # A receipt shows ten digits of the commit, and two commits can share those. The reviewer's summary has all forty.
    if not receipts or not any(login(c) == automatic.LOGIN and automatic.finished(c["body"]) == commit for c in talk):
        out.append("there is no clean review of this commit by Codex")
    elif not any(c["created_at"] < max(receipts) for c in asked):
        out.append("there is no plain request before the review")
    elif max(c["created_at"] for c in asked) >= max(receipts):
        out.append("the reviewer was asked again after its last clean result, so wait for the answer")
    return out


def page(number, commit, lacks, files=()):
    if lacks:
        return "\n".join([f"Pull request {number} at `{commit}` is not ready for the owner:", "", *(f"- {x}" for x in lacks)])
    own = any(f["filename"].startswith(".github/workflows/") for f in files)
    return (f"Pull request {number} at `{commit}` has passing tests and a clean review by Codex.\n"
            + ("It changes a workflow, so it may have changed how its own tests run. Look at that part yourself.\n" if own else "") +
            f"Only the owner may post this, on the control issue:\n\n    /relay adopt {number} {commit}")


def get(path):
    return json.loads(subprocess.check_output(["gh", "api", path], text=True))


def pages(get, path, key=None):
    out, n = [], 1
    while True:
        answer = get(f"{path}?per_page=100&page={n}")
        part = answer[key] if key else answer
        out += part
        if len(part) < 100:
            return out
        n += 1


def look(get, repository, number):
    """(commit, what is missing, changed files), read from GitHub. The policy comes from main, never from the change."""
    repo = f"repos/{repository}"
    pull, issue = get(f"{repo}/pulls/{number}"), f"{repo}/issues/{number}"
    commit, files = pull["head"]["sha"], pages(get, f"{repo}/pulls/{number}/files")
    return commit, missing(
        pull=pull,
        app=(get(issue).get("performed_via_github_app") or {}).get("slug"),
        behind=get(f"{repo}/compare/main...{commit}")["behind_by"],
        files=files,
        runs=pages(get, f"{repo}/commits/{commit}/check-runs", "check_runs"),
        talk=pages(get, f"{issue}/comments"),
        remarks=pages(get, f"{repo}/pulls/{number}/comments"),
        reviews=pages(get, f"{repo}/pulls/{number}/reviews"),
        events=pages(get, f"{issue}/events"),
        policy=json.loads(base64.b64decode(get(f"{repo}/contents/relay/policy.json?ref=main")["content"])),
    ), files


def main(args):
    if len(args) != 2 or not re.fullmatch(r"[\w.-]+/[\w.-]+", args[0]) or not args[1].isdecimal():
        raise SystemExit("Use: python3 -m tools.ready OWNER/REPOSITORY NUMBER")
    try:
        commit, lacks, files = look(get, args[0], int(args[1]))
    except (OSError, subprocess.CalledProcessError):
        print(f"Pull request {args[1]} could not be read, so nothing is known about it.")
        raise SystemExit(2) from None
    print(page(int(args[1]), commit, lacks, files))
    raise SystemExit(1 if lacks else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
