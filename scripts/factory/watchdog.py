"""Reconcile stalled factory work using live GitHub state."""

from datetime import datetime, timedelta, timezone
import json
import os
import re
import subprocess
import sys
from urllib.parse import quote


BOT_ID = 41898282
COPILOT_ID = 198982749
DEPENDABOT_ID = 49699333
MENTION = "<!-- factory-watchdog:copilot:v1:"
OWNER_MARKER = "<!-- factory-watchdog:owner:v1 -->"
BRANCH_MARKER = "<!-- factory-watchdog:branch:v1:"
REQUIRED_CHECKS = {"ci-core", "ci-ios"}


def timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def age(now, value):
    return now - timestamp(value)


def metric(action, number=None):
    event = {"version": 1, "action": action, "time": datetime.now(timezone.utc).isoformat()}
    if number is not None:
        event["number"] = number
    print("factory-metric:v1 " + json.dumps(event, sort_keys=True), flush=True)


def run(*args, allowed=(0,)):
    result = subprocess.run(["gh", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode not in allowed:
        raise RuntimeError(f"GitHub operation failed: {args[0]}")
    return result.stdout


def api(path, *, paginate=False):
    args = ["api"]
    if paginate:
        args += ["--paginate", "--slurp"]
    value = json.loads(run(*args, path))
    if paginate:
        if not isinstance(value, list) or not all(isinstance(page, list) for page in value):
            raise ValueError("invalid paginated response")
        return [entry for page in value for entry in page]
    return value


def write(path, *args):
    run("api", "--method", "POST", path, *args)


def safe_branch(name):
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", name)) and name not in {"main", "factory-assets"}


def trusted_pull(pull, repo, allowed):
    author = pull["user"]
    return (
        pull["state"] == "open" and pull["base"]["ref"] == "main" and
        pull["head"]["repo"] is not None and pull["head"]["repo"]["full_name"] == repo and
        (author["login"] in allowed or author["id"] in {COPILOT_ID, DEPENDABOT_ID, BOT_ID})
    )


def check_state(number):
    result = subprocess.run(
        ["gh", "pr", "checks", str(number), "--repo", os.environ["GH_REPO"], "--required",
         "--json", "name,state,completedAt"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if result.returncode == 1 and not result.stdout and "no checks reported" in result.stderr:
        return "unknown", None
    if result.returncode not in (0, 1, 8):
        raise RuntimeError("GitHub check inspection failed")
    checks = json.loads(result.stdout)
    names = {check["name"] for check in checks}
    if not REQUIRED_CHECKS <= names:
        return "unknown", None
    required = [check for check in checks if check["name"] in REQUIRED_CHECKS]
    failures = [check for check in required if check["state"] in {"FAILURE", "ERROR", "TIMED_OUT", "ACTION_REQUIRED"}]
    if failures:
        times = [check.get("completedAt") for check in failures]
        if not all(value and not value.startswith("0001-") for value in times):
            return "unknown", None
        return "red", max(times)
    return ("green", None) if all(check["state"] == "SUCCESS" for check in required) else ("unknown", None)


def last_mention(comments, sha):
    marker = MENTION + sha + " -->"
    matches = [comment for comment in comments if comment["user"]["id"] == BOT_ID and
               marker in comment.get("body", "")]
    return max(matches, key=lambda comment: comment["created_at"], default=None)


def owner_ping_recent(comments, now):
    return any(comment["user"]["id"] == BOT_ID and OWNER_MARKER in comment.get("body", "") and
               age(now, comment["created_at"]) < timedelta(days=1) for comment in comments)


def plan_action(pull, checks, red_since, comments, now):
    if not pull["draft"] and checks != "red":
        return None
    if age(now, pull["updated_at"]) < timedelta(hours=2):
        return None
    if not pull["draft"] and (red_since is None or age(now, red_since) < timedelta(hours=2)):
        return None
    mention = last_mention(comments, pull["head"]["sha"])
    if mention is None:
        return "copilot"
    return "owner" if age(now, mention["created_at"]) >= timedelta(hours=2) else None


def unchanged(repo, pull):
    current = api(f"repos/{repo}/pulls/{pull['number']}")
    return (current["state"] == "open" and current["head"]["sha"] == pull["head"]["sha"] and
            current["updated_at"] == pull["updated_at"])


def process_branches(repo, now):
    pulls = api(f"repos/{repo}/pulls?state=all&per_page=100", paginate=True)
    existing = {pull["head"]["ref"] for pull in pulls if pull["head"]["repo"] and
                pull["head"]["repo"]["full_name"] == repo}
    branches = api(f"repos/{repo}/branches?per_page=100", paginate=True)
    for branch in branches:
        name, sha = branch["name"], branch["commit"]["sha"]
        if not safe_branch(name) or name in existing:
            continue
        encoded = quote(name, safe="")
        commit = api(f"repos/{repo}/commits/{sha}")
        if age(now, commit["commit"]["committer"]["date"]) < timedelta(minutes=30):
            continue
        comparison = api(f"repos/{repo}/compare/main...{encoded}")
        if comparison["ahead_by"] < 1:
            continue
        live = api(f"repos/{repo}/branches/{encoded}")
        if live["commit"]["sha"] != sha:
            continue
        run_id = os.environ["GITHUB_RUN_ID"]
        if not re.fullmatch(r"[1-9][0-9]*", run_id):
            raise ValueError("invalid watchdog run")
        output = run("pr", "create", "--repo", repo, "--base", "main", "--head", name,
                     "--draft", "--title", f"Finish {name}", "--body",
                     f"Branch: `{name}`\n\n{BRANCH_MARKER}{run_id} -->")
        match = re.search(r"/pull/([1-9][0-9]*)\s*$", output)
        if not match:
            raise ValueError("missing created PR number")
        metric("draft_created", int(match.group(1)))


def process_pulls(repo, allowed, now):
    pulls = api(f"repos/{repo}/pulls?state=open&base=main&per_page=100", paginate=True)
    since = quote((now - timedelta(days=1)).isoformat(), safe="")
    recent = api(f"repos/{repo}/issues/comments?since={since}&per_page=100", paginate=True)
    owner_pinged = owner_ping_recent(recent, now)
    dispatch_merge = False
    for pull in pulls:
        if (not trusted_pull(pull, repo, allowed) or
                any(label["name"] == "factory:halt" for label in pull["labels"])):
            continue
        number = pull["number"]
        checks, red_since = ("unknown", None) if pull["draft"] else check_state(number)
        if checks == "green" and not pull["draft"] and pull.get("auto_merge") is None:
            dispatch_merge = True
        comments = api(f"repos/{repo}/issues/{number}/comments?per_page=100", paginate=True)
        action = plan_action(pull, checks, red_since, comments, now)
        if action is None or not unchanged(repo, pull):
            continue
        if action == "copilot":
            marker = MENTION + pull["head"]["sha"] + " -->"
            body = f"@copilot Please finish this draft or fix the failing checks. {marker}"
            write(f"repos/{repo}/issues/{number}/comments", "-f", f"body={body}")
            metric("copilot_requested", number)
        else:
            labels = {label["name"] for label in pull["labels"]}
            if "factory:stalled" not in labels:
                run("label", "create", "factory:stalled", "--repo", repo, "--color", "b60205", "--force")
                write(f"repos/{repo}/issues/{number}/labels", "-f", "labels[]=factory:stalled")
                metric("stalled_labeled", number)
            if not owner_pinged:
                body = f"@kivarsha Please take a look at this PR. Copilot hasn't made progress for two hours. {OWNER_MARKER}"
                write(f"repos/{repo}/issues/{number}/comments", "-f", f"body={body}")
                metric("owner_notified", number)
                owner_pinged = True
    if dispatch_merge:
        run("workflow", "run", "factory-auto-merge.yml", "--repo", repo, "--ref", "main")
        metric("merge_reconcile_requested")


def label_since(repo, number, name):
    events = api(f"repos/{repo}/issues/{number}/events?per_page=100", paginate=True)
    times = [event["created_at"] for event in events if event["event"] == "labeled" and
             event.get("label") and event["label"]["name"] == name]
    if not times:
        raise ValueError("missing label event")
    return max(times)


def process_issues(repo, now, assign_enabled):
    if assign_enabled:
        ideas = api(f"repos/{repo}/issues?state=open&labels=plan%3Aposted&per_page=100", paginate=True)
        for issue in ideas:
            labels = {label["name"] for label in issue["labels"]}
            if ("pull_request" in issue or issue["assignees"] or
                    labels & {"needs:decision", "factory:halt", "factory:rejected"}):
                continue
            if age(now, label_since(repo, issue["number"], "plan:posted")) >= timedelta(hours=1):
                run("workflow", "run", "factory-assign.yml", "--repo", repo, "--ref", "main")
                metric("assignment_reconcile_requested", issue["number"])
                break
    decisions = api(f"repos/{repo}/issues?state=open&labels=needs%3Adecision&per_page=100", paginate=True)
    for issue in decisions:
        if "pull_request" not in issue and age(now, label_since(repo, issue["number"], "needs:decision")) >= timedelta(hours=48):
            run("workflow", "run", "factory-decisions.yml", "--repo", repo, "--ref", "main")
            metric("decision_reconcile_requested", issue["number"])
            break


def main():
    repo = os.environ["GH_REPO"]
    allowed = json.loads(os.environ["FACTORY_ALLOWED_AUTHORS"])
    if not isinstance(allowed, list) or not allowed or not all(isinstance(user, str) for user in allowed):
        raise ValueError("invalid author allowlist")
    now = datetime.now(timezone.utc)
    failures = []
    for name, operation, args in (
        ("branches", process_branches, (repo, now)),
        ("pull requests", process_pulls, (repo, set(allowed), now)),
        ("issues", process_issues, (repo, now, os.environ.get("FACTORY_ASSIGN_ENABLED") == "true")),
    ):
        try:
            operation(*args)
        except (KeyError, OSError, TypeError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            print(f"Watchdog {name} failed: {type(error).__name__}", file=sys.stderr)
            failures.append(name)
    if failures:
        raise RuntimeError("watchdog reconciliation incomplete")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, TypeError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Watchdog failed: {type(error).__name__}", file=sys.stderr)
        sys.exit(1)
