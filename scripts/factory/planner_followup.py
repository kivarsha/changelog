#!/usr/bin/env python3
"""Verify a published planner comment before any assignment."""

import hashlib
import json
import os
import re
import subprocess
import sys

from scripts.factory.planner import InvalidPlan, form_requires_decision, parse_comment


def decision_brief(plan, comment_id):
    if not plan.decision_needed:
        raise InvalidPlan("invalid plan")
    if not isinstance(comment_id, int) or comment_id <= 0:
        raise InvalidPlan("invalid plan")
    options = "\n".join(
        f"{emoji} {letter}. {text}"
        for emoji, letter, text in zip(
            ("🚀", "🎉", "❤️"), "ABC",
            (re.sub(r"^[ABC][.:)]\s+", "", option) for option in plan.options),
        )
    )
    return (
        f"{plan.question}\n\n{options}\n👎 Hold\n😕 Question\n\n"
        f"👍 Recommendation: {plan.recommendation} @kivarsha\n\n"
        "React to answer. Comment if you need more.\n\n"
        f"<!-- factory-decision:v2:{comment_id} -->\n"
    )


def published_plan(comment, issue_number):
    if (
        not isinstance(comment, dict)
        or not isinstance(comment.get("user"), dict)
        or comment["user"].get("id") != 41898282
        or not isinstance(comment.get("created_at"), str)
        or comment.get("created_at") != comment.get("updated_at")
        or comment.get("issue_url") != f"https://api.github.com/repos/kivarsha/changelog/issues/{issue_number}"
    ):
        raise InvalidPlan("invalid plan")
    return parse_comment(comment.get("body"))


def main():
    issue_number = int(os.environ["ISSUE_NUMBER"])
    comment_id = int(os.environ["COMMENT_ID"])
    if issue_number <= 0 or comment_id <= 0:
        raise ValueError("Invalid issue or comment.")
    result = subprocess.run(
        ["gh", "api", f"repos/kivarsha/changelog/issues/comments/{comment_id}"],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    plan = published_plan(json.loads(result.stdout), issue_number)
    original_body = os.environ["ISSUE_BODY"]
    original_title = os.environ["ISSUE_TITLE"]
    issue = subprocess.run(
        ["gh", "api", f"repos/kivarsha/changelog/issues/{issue_number}"],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    live_issue = json.loads(issue.stdout)
    if live_issue.get("state") != "open" or live_issue.get("body") != original_body or live_issue.get("title") != original_title:
        raise InvalidPlan("issue changed")
    if form_requires_decision(original_body) and not plan.decision_needed:
        raise InvalidPlan("sensitive idea requires a decision")
    input_hash = hashlib.sha256(original_body.encode("utf-8")).hexdigest()
    title_hash = hashlib.sha256(original_title.encode("utf-8")).hexdigest()
    if plan.decision_needed:
        with open(os.path.join(os.environ["RUNNER_TEMP"], "decision-brief.txt"), "w", encoding="utf-8") as brief:
            brief.write(decision_brief(plan, comment_id))
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"decision_needed={'true' if plan.decision_needed else 'false'}\n")
        output.write(f"input_hash={input_hash}\n")
        output.write(f"title_hash={title_hash}\n")


if __name__ == "__main__":
    try:
        main()
    except (InvalidPlan, KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
        print("The published plan could not be verified.", file=sys.stderr)
        sys.exit(1)
