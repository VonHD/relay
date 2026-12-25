"""Codex's automatic pull request reviewer, as Relay sees it.

Measured on 2026-12-25 with five known mistakes in the change: a plain request found all five, and so did
one next to a false report of success. The same request with a slanted instruction added found none, and so did
a plain one when the change brought its own AGENTS.md. The clean results look exactly alike. So the gate must
know how a review was asked for, and not only how it ended.
"""
import json
import re

LOGIN = "chatgpt-codex-connector[bot]"
REQUEST = "@codex review"
STATE = re.compile(r"<!-- codex-review-state:v1 (\{.*?\}) -->")


def asks(text):
    return "@codex" in (text or "").lower()


def finished(body):
    """The full commit id a completed review was about, or None."""
    m = STATE.search(body or "")
    try:
        review = (json.loads(m[1]).get("code_review") if m else None) or {}
    except ValueError:
        return None
    return review.get("commit_sha") if review.get("status") == "completed" else None


def clean(body, commit):
    """Whether this is the reviewer's receipt for that commit, saying it found nothing."""
    return "codex-review-receipt" in body and "Didn't find any major issues" in body and f"`{commit[:10]}`" in body


def finding(comment):
    """One finding as plain text: where, then the title and the explanation."""
    text = re.sub(r"</?(?:sub|sup|br|p|details|summary)\b[^>]*>|<!--.*?-->|!\[[^\]]*\]\([^)]*\)|\*\*", "", comment["body"]).split("Useful? React with")[0]
    return f"{comment['path']}:{comment.get('line') or comment.get('original_line')}: {' '.join(text.split())}"[:1500]
