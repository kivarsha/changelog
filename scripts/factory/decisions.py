"""Handle synthetic-data-only decision reminders and owner replies."""

from datetime import datetime, timedelta, timezone
import json
import os
import re
import subprocess
import sys

from scripts.factory.planner import InvalidPlan, parse_comment
from scripts.factory.watchdog import metric
from scripts.factory.decision_reactions import select


_BOT = 41898282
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
    plans = [comment for comment in bot_comments if "Factory plan (v1)" in comment.get("body", "")]
    if len(plans) != 1 or not isinstance(plans[0].get("id"), int) or plans[0]["id"] <= 0:
        raise ValueError("ambiguous decision")
    marker = f'<!-- factory-decision:v2:{plans[0]["id"]} -->'
    reminder = f'<!-- factory-decision-reminder:v2:{plans[0]["id"]} -->'
    briefs = [comment for comment in bot_comments if marker in comment.get("body", "")]
    if len(briefs) != 1:
        raise ValueError("ambiguous decision")
    brief = briefs[0]
    if any(item.get("created_at") != item.get("updated_at") for item in (brief, plans[0])):
        raise ValueError("edited decision")
    plan = parse_comment(plans[0]["body"])
    if not plan.decision_needed:
        raise ValueError("not a decision")
    brief_time = timestamp(brief["created_at"])
    replies = {comment["body"].strip() for comment in comments if valid_reply(comment, brief_time, len(plan.options))}
    reminded = any(reminder in comment.get("body", "") for comment in bot_comments)
    return plan, brief_time, len(replies) == 1, reminded, len(replies) > 1, plans[0]["id"]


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


def reaction_choice(repo, entries, plan_id, brief_time, option_count):
    marker = f"<!-- factory-decision:v2:{plan_id} -->"
    briefs = [
        item for item in entries
        if item.get("user", {}).get("id") == _BOT and marker in item.get("body", "")
    ]
    if len(briefs) != 1:
        raise ValueError("ambiguous decision")
    brief = briefs[0]
    if "React to answer. Comment if you need more." not in brief["body"]:
        return None
    brief_id = brief.get("id")
    if type(brief_id) is not int or brief_id <= 0:
        raise ValueError("invalid brief")
    reactions = api(f"repos/{repo}/issues/comments/{brief_id}/reactions?per_page=100", paginate=True)
    choice = select(reactions, brief_time, option_count)
    if not choice:
        return None
    reaction_times = [
        timestamp(item["created_at"]) for item in reactions
        if item.get("user", {}).get("login", "").casefold() == "kivarsha"
        and item.get("content") in ("+1", "rocket", "tada", "heart", "-1", "confused")
        and timestamp(item["created_at"]) >= brief_time
    ]
    command_times = [
        timestamp(item["created_at"]) for item in entries
        if valid_reply(item, brief_time, option_count) or (
            isinstance(item.get("user"), dict) and item["user"].get("login", "").casefold() == "kivarsha"
            and item.get("body", "").strip() == "/reject"
            and item.get("created_at") == item.get("updated_at")
            and timestamp(item["created_at"]) > brief_time
        )
    ]
    if command_times:
        latest_command = max(command_times)
        latest_reaction = max(reaction_times)
        if latest_command > latest_reaction:
            return None
        if latest_command == latest_reaction:
            return ("ambiguous", None, None)
    return choice


def acknowledge_reaction(number, entries, plan_id, choice, assign_enabled, assigned=False):
    if not choice:
        return
    result, reaction_id, content = choice
    marker_id = "ambiguous" if result == "ambiguous" else str(reaction_id)
    marker = f"<!-- factory-reaction-ack:v1:{plan_id}:{marker_id} -->"
    if any(item.get("user", {}).get("id") == _BOT and marker in item.get("body", "") for item in entries):
        return
    if result == "ambiguous":
        message = "@kivarsha Two answers have the same timestamp. Please remove all but your choice."
    elif result == "invalid":
        message = "@kivarsha That reaction has no matching option. Please choose an option shown above."
    elif result == "hold":
        message = ("Got it: hold (👎). Copilot is already assigned; please comment with changes."
                   if assigned else "Got it: hold (👎). Assignment is paused.")
    elif result == "question":
        message = ("Got it: question (😕). Copilot is already assigned; please comment with your question."
                   if assigned else "Got it: question (😕). I'll wait for your comment.")
    else:
        emoji = {"+1": "👍", "rocket": "🚀", "tada": "🎉", "heart": "❤️"}[content]
        selection = "recommendation" if result == "recommendation" else result
        if assigned:
            status = "Copilot is already assigned; please comment with changes."
        elif assign_enabled:
            status = "Assignment will check your answer."
        else:
            status = "Waiting for the assignment switch; it starts automatically."
        message = f"Got it: {selection} ({emoji}). {status}"
    subprocess.run(
        ["gh", "issue", "comment", str(number), "--body", f"{message}\n\n{marker}"],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )


def main():
    repo = os.environ["GH_REPO"]
    if sys.argv[1:] in (["remind"], ["reconcile"]):
        issues = api(f"repos/{repo}/issues?state=open&labels=needs%3Adecision&per_page=100", paginate=True)
        allowed = json.loads(os.environ["FACTORY_ALLOWED_AUTHORS"])
        if not isinstance(allowed, list) or not all(isinstance(item, str) for item in allowed):
            raise ValueError("invalid allowlist")
        failed = False
        dispatch_assignment = False
        for issue in issues:
            if "pull_request" in issue or issue["user"]["login"].casefold() not in {a.casefold() for a in allowed}:
                continue
            number = int(issue["number"])
            try:
                entries = comments(repo, number)
                plan, when, answered, reminded, conflicted, plan_id = state(entries)
                choice = reaction_choice(repo, entries, plan_id, when, len(plan.options))
                if sys.argv[1:] == ["reconcile"]:
                    assigned = any(assignee.get("id") == 198982749 or
                                   assignee.get("login") == "copilot-swe-agent[bot]"
                                   for assignee in issue.get("assignees", []))
                    acknowledge_reaction(number, entries, plan_id, choice,
                                         os.environ.get("FACTORY_ASSIGN_ENABLED") == "true", assigned)
                    if (choice and choice[0] in ("recommendation", "A", "B", "C") and
                            os.environ.get("FACTORY_ASSIGN_ENABLED") == "true" and
                            not assigned):
                        dispatch_assignment = True
                if choice:
                    continue
                if not answered and not reminded and datetime.now(timezone.utc) >= when + timedelta(hours=48):
                    message = ("Conflicting replies need resolving; remove superseded replies."
                               if conflicted else
                               "A decision is waiting. If replies conflict, remove superseded replies.")
                    subprocess.run(
                        ["gh", "issue", "comment", str(number), "--body",
                         f"@kivarsha {message}\n\n<!-- factory-decision-reminder:v2:{plan_id} -->"],
                        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    )
                    metric("decision_reminded", number)
            except (InvalidPlan, KeyError, TypeError, ValueError, subprocess.SubprocessError):
                print(f"Decision follow-up failed for issue #{number}.", file=sys.stderr)
                failed = True
        if dispatch_assignment:
            subprocess.run(
                ["gh", "workflow", "run", "factory-assign.yml", "--repo", repo, "--ref", "main"],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            )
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
