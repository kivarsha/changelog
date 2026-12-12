"""Handle synthetic-data-only decision reminders and owner replies."""

from datetime import datetime, timedelta, timezone
import json
import os
import re
import subprocess
import sys
from urllib.parse import quote

from scripts.factory import parking
from scripts.factory.planner import InvalidPlan, parse_comment
from scripts.factory.watchdog import metric


_BOT = 41898282


def timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def valid_reply(comment, brief_time, option_count, *, include_reject=False):
    if not isinstance(comment, dict) or not isinstance(comment.get("user"), dict):
        return False
    if comment["user"].get("login", "").casefold() != "kivarsha":
        return False
    if comment.get("updated_at") != comment.get("created_at") or timestamp(comment["created_at"]) <= brief_time:
        return False
    body = comment.get("body", "").strip()
    if body == "/approve" or (include_reject and body == "/reject"):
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
    replies = {
        comment["body"].strip() for comment in comments
        if valid_reply(comment, brief_time, len(plan.options), include_reject=True)
    }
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


def update_labels(repo, number, labels, answered, issue_comments, plan_id):
    path = f"repos/{repo}/issues/{number}/labels"
    wanted, unwanted = ("decision:made", "needs:decision") if answered else ("needs:decision", "decision:made")
    if wanted not in labels:
        repo_labels = api(f"repos/{repo}/labels?per_page=100", paginate=True)
        if not any(label["name"] == wanted for label in repo_labels):
            color = "146b3a" if answered else "c26b00"
            subprocess.run(["gh", "label", "create", wanted, "--repo", repo, "--color", color],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        subprocess.run(["gh", "api", "--method", "POST", path, "-f", f"labels[]={wanted}"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if unwanted in labels:
        subprocess.run(["gh", "api", "--method", "DELETE", f"{path}/{quote(unwanted, safe='')}"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if answered and "factory:parked" in labels and parking.decision_matches(repo, number, issue_comments, plan_id):
        subprocess.run(["gh", "api", "--method", "DELETE", f"{path}/factory%3Aparked"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def main():
    repo = os.environ["GH_REPO"]
    if sys.argv[1:] == ["remind"]:
        issues = api(f"repos/{repo}/issues?state=open&per_page=100", paginate=True)
        allowed = json.loads(os.environ["FACTORY_ALLOWED_AUTHORS"])
        if not isinstance(allowed, list) or not all(isinstance(item, str) for item in allowed):
            raise ValueError("invalid allowlist")
        failed = False
        for issue in issues:
            if "pull_request" in issue or issue["user"]["login"].casefold() not in {a.casefold() for a in allowed}:
                continue
            number = int(issue["number"])
            try:
                labels = {label["name"] for label in issue["labels"]}
                if "factory:halt" in labels or not labels.intersection({"needs:decision", "decision:made"}):
                    continue
                issue_comments = comments(repo, number)
                _, when, answered, reminded, conflicted, plan_id = state(issue_comments)
                update_labels(repo, number, labels, answered, issue_comments, plan_id)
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
            except (InvalidPlan, KeyError, RuntimeError, TypeError, ValueError, subprocess.SubprocessError):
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
