#!/usr/bin/env python3
"""Verify a published planner comment before any assignment."""

import json
import os
import subprocess
import sys

from scripts.factory.planner import InvalidPlan, parse_comment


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
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"decision_needed={'true' if plan.decision_needed else 'false'}\n")


if __name__ == "__main__":
    try:
        main()
    except (InvalidPlan, KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
        print("The published plan could not be verified.", file=sys.stderr)
        sys.exit(1)
