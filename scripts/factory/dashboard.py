"""Generate the public factory dashboard snapshot from GitHub metadata."""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.factory.metrics import recent_human_dispatches


CHECKS = ("ci-core", "ci-ios")
PAGE = "pageInfo { hasNextPage endCursor }"
ACTOR = "__typename login ... on Bot { databaseId }"
LABELS = "nodes { name } " + PAGE
CONTEXTS = """nodes { ... on CheckRun {
  name startedAt status conclusion checkSuite { workflowRun { event runNumber } }
} } """ + PAGE
COMMON = f"""
  id number title updatedAt author {{ {ACTOR} }} editor {{ {ACTOR} }} lastEditedAt
  renames: timelineItems(last: 1, itemTypes: [RENAMED_TITLE_EVENT]) {{
    nodes {{ ... on RenamedTitleEvent {{ actor {{ {ACTOR} }} }} }}
  }}
  labels(first: 100) {{ {LABELS} }}
"""
ISSUE = COMMON + "assignees(first: 1) { totalCount }"
PR = COMMON + f"""
  mergedAt headRepository {{ nameWithOwner }} isDraft autoMergeRequest {{ enabledAt }}
  commits(last: 1) {{ nodes {{ commit {{ statusCheckRollup {{
    id contexts(first: 100) {{ {CONTEXTS} }}
  }} }} }} }}
"""


def graphql(query, variables):
    result = subprocess.run(
        ["gh", "api", "graphql", "--input", "-"],
        input=json.dumps({"query": query, "variables": variables}),
        text=True, capture_output=True, timeout=60, check=True,
    )
    response = json.loads(result.stdout)
    if "errors" in response:
        raise ValueError("Incomplete GraphQL response")
    return response["data"]


class Repository:
    def __init__(self, repo):
        owner, name = repo.split("/")
        self.variables = {"owner": owner, "name": name}

    def read(self, fields="", extra="", **variables):
        query = f"""query($owner: String!, $name: String! {extra}) {{
          repository(owner: $owner, name: $name) {{ visibility {fields} }}
        }}"""
        repo = graphql(query, self.variables | variables)["repository"]
        if not repo or repo["visibility"] != "PUBLIC":
            raise ValueError("Public repository required")
        return repo

    def listing(self, field, arguments, fields):
        selection = f"items: {field}({arguments}, first: 25, after: $cursor) {{ nodes {{ {fields} }} {PAGE} }}"
        fetch = lambda cursor: self.read(selection, ", $cursor: String", cursor=cursor)["items"]
        yield from pages(fetch(None), fetch)

    def children(self, item, kind, field, selection):
        def fetch(cursor):
            # Continue the original object's connection, even if the PR head has moved.
            query = f"""query($id: ID!, $cursor: String!) {{
              node(id: $id) {{ ... on {kind} {{ {field}(first: 100, after: $cursor) {{ {selection} }} }} }}
            }}"""
            return graphql(query, {"id": item["id"], "cursor": cursor})["node"][field]
        yield from pages(item[field], fetch)


def pages(page, fetch):
    seen = set()
    while True:
        yield from page["nodes"]
        info = page["pageInfo"]
        if not info["hasNextPage"]:
            return
        cursor = info["endCursor"]
        if not cursor or cursor in seen:
            raise ValueError("Incomplete pagination")
        seen.add(cursor)
        page = fetch(cursor)


def allowed_actor(actor, allowed):
    return actor and (actor["login"] in allowed or (
        actor["__typename"] == "Bot" and actor["databaseId"] in (198982749, 49699333)
    ))


def admitted(item, allowed):
    if not allowed_actor(item["author"], allowed):
        return False
    if (item["lastEditedAt"] or item["editor"]) and not allowed_actor(item["editor"], allowed):
        return False
    # Title changes have their own timeline events, separate from body edits.
    return all(event and allowed_actor(event["actor"], allowed) for event in item["renames"]["nodes"])


def check_status(run):
    if run["status"] in {"REQUESTED", "QUEUED", "WAITING", "PENDING", "IN_PROGRESS"}:
        return "pending"
    if run["status"] != "COMPLETED":
        return "unknown"
    return {
        "SUCCESS": "passing", "FAILURE": "failing", "TIMED_OUT": "failing",
        "ACTION_REQUIRED": "failing", "STARTUP_FAILURE": "failing",
        "SKIPPED": "skipped", "CANCELLED": "cancelled",
    }.get(run["conclusion"], "unknown")


def pr_checks(repo, item):
    latest = {}
    for entry in item["commits"]["nodes"]:
        rollup = entry["commit"]["statusCheckRollup"]
        if rollup is None:
            continue
        for run in repo.children(rollup, "StatusCheckRollup", "contexts", CONTEXTS):
            name = run.get("name")
            if name not in CHECKS:
                continue
            workflow = (run["checkSuite"] or {}).get("workflowRun")
            if not workflow or workflow["event"] != "pull_request":
                continue
            # Unstarted attempts must not inherit green from an older attempt.
            order = (workflow["runNumber"], run["startedAt"] or "9999")
            status = check_status(run)
            if name not in latest or order > latest[name][0]:
                latest[name] = (order, status)
            elif order == latest[name][0] and latest[name][1] != status:
                latest[name] = (order, "unknown")
    return {name: latest[name][1] if name in latest else "unknown" for name in CHECKS}


def stage(item, labels, kind, checks):
    if item.get("mergedAt"):
        return "shipped"
    if labels & {"needs:decision", "factory:halt"}:
        return "owner"
    if labels & {"factory:parked", "factory:rejected"}:
        return "idea"
    if kind == "issue":
        if item["assignees"]["totalCount"]:
            return "building"
        return "planning" if "plan:posted" in labels else "idea"
    if item["isDraft"]:
        return "building"
    if item["autoMergeRequest"] and all(status == "passing" for status in checks.values()):
        return "merging"
    return "ci"


def timestamp(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Missing timezone")
    return result.astimezone(timezone.utc)


def iso(value):
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def snapshot(name, allowed, now):
    if not isinstance(allowed, list) or not allowed or not all(isinstance(s, str) and s for s in allowed):
        raise ValueError("Invalid author configuration")
    repo = Repository(name)
    repo.read()  # Check visibility before requesting any text.
    cutoff = now - timedelta(days=7)
    cards = []
    for kind, field, args, fields in (
        ("issue", "issues", "states: OPEN", ISSUE),
        ("pr", "pullRequests", 'states: OPEN, baseRefName: "main"', PR),
        ("pr", "pullRequests", 'states: MERGED, baseRefName: "main", orderBy: {field: UPDATED_AT, direction: DESC}', PR),
    ):
        for item in repo.listing(field, args, fields):
            updated = timestamp(item["updatedAt"])
            if item.get("mergedAt"):
                if updated < cutoff:
                    break
                if timestamp(item["mergedAt"]) < cutoff:
                    continue
            if kind == "pr" and (item["headRepository"] or {}).get("nameWithOwner") != name:
                continue
            if not admitted(item, allowed):
                continue
            labels = {n["name"] for n in repo.children(item, "Issue" if kind == "issue" else "PullRequest", "labels", LABELS)}
            checks = pr_checks(repo, item) if kind == "pr" else dict.fromkeys(CHECKS, "not-applicable")
            cards.append({
                "stage": stage(item, labels, kind, checks), "kind": kind, "number": item["number"],
                "title": item["title"], "updatedAt": iso(updated), "checks": checks,
            })
    dispatches = recent_human_dispatches(name, now)
    repo.read()  # Fail closed if visibility changed while collecting pages.
    cards.sort(key=lambda card: (card["updatedAt"], card["number"]), reverse=True)
    return {"updatedAt": iso(now), "cards": cards, "humanDispatches72h": dispatches}


if __name__ == "__main__":
    try:
        result = snapshot(os.environ["GITHUB_REPOSITORY"], json.loads(os.environ["FACTORY_ALLOWED_AUTHORS"]),
                          datetime.now(timezone.utc))
        print(json.dumps(result, ensure_ascii=False))
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        sys.exit("Dashboard snapshot unavailable")
