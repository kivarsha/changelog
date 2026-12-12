"""Publish numeric snapshots and propose fixes without assigning or changing work."""

from datetime import date, datetime, timedelta, timezone
import json
import math
import os
from statistics import median
from urllib.parse import urlencode

from scripts.factory.diff_inventory import classify
from scripts.factory.metrics import KEYS, collect
from scripts.factory.watchdog import BOT_ID, api, run, timestamp


LABEL = "factory:improve"
PROPOSAL = "<!-- factory-retro:v1 "
DAY = timedelta(days=1)
# All candidates preserve the existing checks. Never infer permission to relax one.
CANDIDATES = (
    ("startup_failures", "Diagnose recurring workflow startup failures",
     "Trace the first startup error and fix its cause without skipping the workflow.", 0),
    ("red_rounds", "Catch recurring CI failures before push",
     "Move feedback for the first failing required check earlier. Keep that check required.", 0),
    ("macos_queue_wait_min", "Reduce macOS runner queue time",
     "Identify redundant runner demand without reducing required test or scan coverage.", 1),
)


def week(day):
    return day.strftime("%G-W%V")


def marked_comment(comments, marker):
    found = [c for c in comments if c["user"]["id"] == BOT_ID and
             (c.get("body") or "").startswith(marker + "\n")]
    if len(found) > 1:
        raise ValueError("ambiguous factory comment")
    return found[0] if found else None


def save_comment(repo, number, existing, body):
    if not existing:
        run("api", "--method", "POST", f"repos/{repo}/issues/{number}/comments", "-f", f"body={body}")
    elif existing["body"] != body:
        run("api", "--method", "PATCH", f"repos/{repo}/issues/comments/{int(existing['id'])}",
            "-f", f"body={body}")


def ledger(comments, day):
    marker = f"<!-- factory-metrics:v1 {week(day)}"
    comment = marked_comment(comments, marker)
    records = {}
    if comment:
        payload = comment["body"].removeprefix(marker + "\n")
        if not payload.endswith("\n-->"):
            raise ValueError("invalid metrics comment")
        records = json.loads(payload.removesuffix("\n-->"))
        for key, row in records.items():
            if (week(date.fromisoformat(key)) != week(day) or set(row) != set(KEYS) or
                not all(v is None or (type(v) in (int, float) and math.isfinite(v) and v >= 0)
                        for v in row.values())):
                raise ValueError("invalid metrics record")
    return marker, comment, records


def recommendations(records):
    for metric, title, action, target in CANDIDATES:
        samples = [row[metric] for row in records.values() if row.get(metric) is not None]
        if sum(value > target for value in samples) < 2:
            continue
        baseline = median(samples)
        if baseline > target:
            yield metric, title, action, f"Median daily {metric}: {baseline:g} across {len(samples)} observed days.", target


def publish_proposals(repo, records, sunday, now):
    cutoff = now - 7 * DAY
    opened = [i for i in api(f"repos/{repo}/issues?state=open&labels={LABEL}&per_page=100", paginate=True)
              if "pull_request" not in i]
    since = urlencode({"since": cutoff.isoformat()})
    recent = [i for i in api(f"repos/{repo}/issues?state=all&{since}&per_page=100", paginate=True)
              if "pull_request" not in i and timestamp(i["created_at"]) >= cutoff and
              (any(label["name"] == LABEL for label in i["labels"]) or
               (i["user"]["id"] == BOT_ID and (i["body"] or "").startswith(PROPOSAL)))]
    slots = max(0, 3 - max(len(opened), len(recent)))
    links = [int(i["number"]) for i in opened if i["user"]["id"] == BOT_ID]
    for metric, title, action, evidence, target in recommendations(records):
        marker = f"{PROPOSAL}{week(sunday)} {metric} -->"
        if not slots:
            break
        if any(i["title"] == title for i in opened) or any(
                (i["body"] or "").startswith(marker) for i in recent):
            continue
        acceptance = (f"Measure {metric} over the next 7 days. Target: {target} or lower. "
                      "Compare at least five comparable changes and preserve all required checks.")
        form = urlencode(dict(template="idea.yml", title=title, problem=evidence,
                              outcome=action, acceptance=acceptance))
        body = (f"{marker}\nWeek {week(sunday)} (UTC). Class: speed-only.\n\n{evidence}\n\n"
                f"{action}\n\n{acceptance}\n\n"
                f"[Review and submit this idea to the planner](https://github.com/{repo}/issues/new?{form}).")
        # Create with its label in one request. A missing label would otherwise break quota tracking.
        if not opened and not links:
            labels = api(f"repos/{repo}/labels?per_page=100", paginate=True)
            if not any(label["name"] == LABEL for label in labels):
                run("label", "create", LABEL, "--repo", repo, "--color", "1d76db")
        issue = json.loads(run("api", "--method", "POST", f"repos/{repo}/issues",
                               "-f", f"title={title}", "-f", f"body={body}", "-f", f"labels[]={LABEL}"))
        links.append(int(issue["number"]))
        slots -= 1
    return links


def guardrail_reviews(repo, sunday):
    window = f"{sunday - 6 * DAY}..{sunday}"
    search = f"merged:{window} base:main"
    try:
        pulls = json.loads(run("pr", "list", "--repo", repo, "--state", "merged", "--search", search,
                               "--limit", "101", "--json", "number"))
        if len(pulls) > 100:
            raise ValueError("review window exceeds lookup limit")
        changes = []
        for pull in pulls:
            number = int(pull["number"])
            paths = json.loads(run("api", "--paginate", "--slurp", f"repos/{repo}/pulls/{number}/files?per_page=100",
                                   "--jq", "[.[][] | [.filename, .previous_filename]]"))
            # GitHub truncates at 3,000 files. Ask for review if the diff could be incomplete.
            if len(paths) >= 3000 or classify([("M", p) for pair in paths for p in pair if p])["control_plane"]:
                changes.append(f"#{number}")
        return "Review merged factory guardrail changes: " + ", ".join(changes) + "." if changes else None
    except (RuntimeError, ValueError, KeyError):
        query = urlencode({"q": f"is:pr {search}"})
        return f"Guardrail lookup was incomplete. [Check this week's merges](https://github.com/{repo}/pulls?{query})."


def digest(repo, links, expiry, today, guardrails=None):
    base = f"https://github.com/{repo}"
    query = "q=is%3Aopen+label%3Aneeds%3Adecision"
    lines = [f"Open decisions awaiting your reply: [issues]({base}/issues?{query}) and "
             f"[pull requests]({base}/pulls?{query})."]
    if guardrails:
        lines.append(guardrails)
    if links:
        lines.append("Review the proposed fixes and submit the ideas you want planned: " +
                     ", ".join(f"#{n}" for n in sorted(links)) + ".")
    if expiry <= today:
        lines.append(f"The recorded assignment token expiry was {expiry}. Replace the token privately "
                     "and update the expiry date.")
    else:
        lines.append(f"Renew the 30-day assignment token privately before {expiry}, then update the expiry date.")
    return "\n\n".join(lines)


def expiry_date(value):
    try:
        expiry = date.fromisoformat(value)
        if str(expiry) == value:
            return expiry
    except ValueError:
        pass
    raise ValueError("assignment expiry must be YYYY-MM-DD")


def main():
    repo = os.environ["GH_REPO"]
    number = int(os.environ["FACTORY_CONTROLS_ISSUE"])
    now = datetime.now(timezone.utc)
    today = now.date()
    day = today - DAY
    controls = api(f"repos/{repo}/issues/{number}")
    if "pull_request" in controls or controls["state"] != "open":
        raise ValueError("configure an open controls issue")
    if any(label["name"] == "factory:halt" for label in controls["labels"]):
        return
    comments = api(f"repos/{repo}/issues/{number}/comments?per_page=100", paginate=True)
    marker, comment, records = ledger(comments, day)
    sample = collect(repo, day)
    previous = records.get(str(day), {})
    records[str(day)] = {k: v if v is not None else previous.get(k) for k, v in sample.items()}
    save_comment(repo, number, comment, marker + "\n" + json.dumps(records, sort_keys=True, allow_nan=False) + "\n-->")
    if os.environ.get("WEEKLY_RETRO") == "true":
        expiry = expiry_date(os.environ["ASSIGNMENT_EXPIRY"])
        sunday = today - (today.weekday() + 1) * DAY
        if week(day) != week(sunday):
            _, _, records = ledger(comments, sunday)
        links = publish_proposals(repo, records, sunday, now)
        marker = f"<!-- factory-digest:v1 {week(sunday)} -->"
        save_comment(repo, number, marked_comment(comments, marker),
                     marker + "\n" + digest(repo, links, expiry, today, guardrail_reviews(repo, sunday)))


if __name__ == "__main__":
    main()
