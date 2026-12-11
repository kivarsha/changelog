"""Handle synthetic-data-only decision reminders and owner replies."""

from datetime import datetime, timedelta, timezone
import json
import os
import re
import subprocess
import sys

from scripts.factory.planner import InvalidPlan, parse_comment


_BOT = 41898282
_BRIEF = "<!-- factory-decision:v1 -->"
_REMINDER = "<!-- factory-decision-reminder:v1 -->"


def timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def valid_reply(comment, brief_time, option_count):
    if not isinstance(comment, dict) or not isinstance(comment.get("user"), dict):
        return False
    if comment["user"].get("login", "").casefold() != "kivarsha":
        return False
    if comment.get("updated_at") != comment.get("created_at") or timestamp(comment["created_at"]) <= brief_time:
        return False
    body = comment.get("body", "").strip()
    if body == "/approve":
        return True
    match = re.fullmatch(r"/decide ([ABC])", body)
    return bool(match and "ABC".index(match.group(1)) < option_count)


def state(comments):
    bot_comments = [
        comment for comment in comments
        if isinstance(comment, dict) and isinstance(comment.get("user"), dict)
        and comment["user"].get("id") == _BOT
    ]
    briefs = [comment for comment in bot_comments if _BRIEF in comment.get("body", "")]
    plans = [comment for comment in bot_comments if "Factory plan (v1)" in comment.get("body", "")]
    if len(briefs) != 1 or len(plans) != 1:
        raise ValueError("ambiguous decision")
    brief = briefs[0]
    if any(item.get("created_at") != item.get("updated_at") for item in (brief, plans[0])):
        raise ValueError("edited decision")
    plan = parse_comment(plans[0]["body"])
    if not plan.decision_needed:
        raise ValueError("not a decision")
    brief_time = timestamp(brief["created_at"])
    answered = any(valid_reply(comment, brief_time, len(plan.options)) for comment in comments)
    reminded = any(_REMINDER in comment.get("body", "") for comment in bot_comments)
    return plan, brief_time, answered, reminded


def api(path, paginate=False):
    command = ["gh", "api"]
    if paginate:
        command.extend(["--paginate", "--slurp"])
    result = subprocess.run(command + [path], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    data = json.loads(result.stdout)
    if paginate:
        if not isinstance(data, list) or not all(isinstance(page, list) for page in data):
            raise ValueError("invalid API response")
        return [item for page in data for item in page]
    return data


def comments(repo, issue):
    return api(f"repos/{repo}/issues/{issue}/comments?per_page=100", paginate=True)


def main():
    repo = os.environ["GH_REPO"]
    if sys.argv[1:] == ["remind"]:
        issues = api(f"repos/{repo}/issues?state=open&labels=needs%3Adecision&per_page=100", paginate=True)
        allowed = json.loads(os.environ["FACTORY_ALLOWED_AUTHORS"])
        if not isinstance(allowed, list) or not all(isinstance(item, str) for item in allowed):
            raise ValueError("invalid allowlist")
        failed = False
        for issue in issues:
            if "pull_request" in issue or issue["user"]["login"].casefold() not in {a.casefold() for a in allowed}:
                continue
            number = int(issue["number"])
            try:
                _, when, answered, reminded = state(comments(repo, number))
                if not answered and not reminded and datetime.now(timezone.utc) >= when + timedelta(hours=48):
                    subprocess.run(
                        ["gh", "issue", "comment", str(number), "--body",
                         "@kivarsha A decision is waiting.\n\n" + _REMINDER],
                        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    )
            except (InvalidPlan, KeyError, TypeError, ValueError, subprocess.SubprocessError):
                print(f"Decision follow-up failed for issue #{number}.", file=sys.stderr)
                failed = True
        if failed:
            raise ValueError("one or more decision follow-ups failed")
    else:
        raise ValueError("invalid operation")


if __name__ == "__main__":
    try:
        main()
    except (InvalidPlan, KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
        print("Decision processing failed; inspect the run status.", file=sys.stderr)
        sys.exit(1)
