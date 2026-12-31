"""Say what a pull request still lacks before the owner is asked to put it on main with `/relay adopt`.

`adopt` judges nothing: the owner's comment is the whole authority. So whoever asks for that comment should
first look whether tests and another provider's review exist for that exact commit. This only reads.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

from relay.adapters import codex_review as automatic
from relay.adapters import signatures

TESTS, RUNNER = "tests", "github-actions"
OWN_APP = automatic.LOGIN.removesuffix("[bot]")


def missing(pull, app, behind, files, runs, talk, remarks, reviews, steering):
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
    return out + tests(runs) + steers(pull, files, steering) + review(commit, app, talk, remarks, reviews)


def tests(runs):
    out = []
    if not any(r["name"] == TESTS and r["app"]["slug"] == RUNNER for r in runs):
        out.append("no tests ran on GitHub for this commit")
    for r in runs:
        if r["status"] != "completed":
            out.append(f"the check {r['name']!r} is {r['status']}")
        elif r["conclusion"] != "success":
            out.append(f"the check {r['name']!r} ended with {r['conclusion']}")
    return out


def steers(pull, files, steering):
    """A reviewer reads instructions from the change itself, and then its silence is worth nothing."""
    if len(files) != pull["changed_files"]:
        return [f"GitHub listed only {len(files)} of {pull['changed_files']} files, so read the change yourself"]
    names = [n for f in files for n in (f["filename"], f.get("previous_filename")) if n]
    return [f"it changes {n!r}, which can steer the reviewer" for n in names if set(n.split("/")) & set(steering)]


def unedited(comment):
    return comment["updated_at"] == comment["created_at"]


def review(commit, app, talk, remarks, reviews):
    out = []
    if app == OWN_APP:
        out.append("the reviewer is from the same provider as the pull request, so another one must review it")
    if any(r["user"]["login"] == automatic.LOGIN and r["commit_id"] == commit for r in reviews):
        out.append("the reviewer found something in this commit")
    asked = [c for c in talk + remarks if automatic.asks(c["body"]) and "review" in c["body"].lower() and not c["user"]["login"].endswith("[bot]")]
    for c in asked:
        if signatures.comment(c["body"]) != automatic.REQUEST or not unedited(c):
            out.append(f"a review request by {c['user']['login']} was worded or edited, so it may have steered the reviewer")
    receipts = [c["created_at"] for c in talk if c["user"]["login"] == automatic.LOGIN and unedited(c) and automatic.clean(c["body"], commit)]
    if not receipts:
        out.append("there is no clean review of this commit by another provider")
    elif not any(c["created_at"] < max(receipts) for c in asked):
        out.append("there is no plain request before the review")
    return out


def page(number, commit, lacks):
    if lacks:
        return "\n".join([f"Pull request {number} at `{commit}` is not ready for the owner:", "", *(f"- {x}" for x in lacks)])
    return (f"Pull request {number} at `{commit}` has passing tests and a clean review by another provider.\n"
            f"Only the owner may post this, on the control issue:\n\n    /relay adopt {number} {commit}")


def get(path):
    return json.loads(subprocess.check_output(["gh", "api", path], text=True))


def pages(path, key=None):
    out, n = [], 1
    while True:
        answer = get(f"{path}?per_page=100&page={n}")
        part = answer[key] if key else answer
        out += part
        if len(part) < 100:
            return out
        n += 1


def main():
    if len(sys.argv) != 3 or not re.fullmatch(r"[\w.-]+/[\w.-]+", sys.argv[1]) or not sys.argv[2].isdecimal():
        raise SystemExit("Use: python3 -m tools.ready OWNER/REPOSITORY NUMBER")
    repo, number = f"repos/{sys.argv[1]}", int(sys.argv[2])
    pull = get(f"{repo}/pulls/{number}")
    commit = pull["head"]["sha"]
    policy = json.loads((Path(__file__).parents[1] / "relay/policy.json").read_text())
    lacks = missing(
        pull=pull,
        app=(get(f"{repo}/issues/{number}").get("performed_via_github_app") or {}).get("slug"),
        behind=get(f"{repo}/compare/main...{commit}")["behind_by"],
        files=pages(f"{repo}/pulls/{number}/files"),
        runs=pages(f"{repo}/commits/{commit}/check-runs", "check_runs"),
        talk=pages(f"{repo}/issues/{number}/comments"),
        remarks=pages(f"{repo}/pulls/{number}/comments"),
        reviews=pages(f"{repo}/pulls/{number}/reviews"),
        steering=policy["never_changed"],
    )
    print(page(number, commit, lacks))
    raise SystemExit(1 if lacks else 0)


if __name__ == "__main__":
    main()
