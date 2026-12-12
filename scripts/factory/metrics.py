"""Numeric Actions metrics by UTC workflow-run creation day. Minutes are not billing data."""

from datetime import datetime, time, timedelta, timezone
import json
import re
from statistics import median
from urllib.parse import urlencode

from scripts.factory import watchdog


WORKFLOWS = ".github/workflows/"
REQUIRED = {WORKFLOWS + "ci.yml": "ci-core", WORKFLOWS + "ci-ios.yml": "ci-ios"}
LINUX_ONLY = {WORKFLOWS + name for name in (
    "ci.yml", "copilot-setup-steps.yml", "factory-assign.yml", "factory-auto-merge.yml",
    "factory-canary.yml", "factory-command-acks.yml", "factory-decisions.yml",
    "factory-dependabot.yml", "factory-planner.lock.yml", "factory-retro.yml",
    "factory-watchdog.yml", "release.yml",
)}
MACOS_ONLY = {WORKFLOWS + name for name in ("ci-ios.yml", "codeql-swift-shadow.yml")}
PLANNER = WORKFLOWS + "factory-planner.lock.yml"
RED = {"failure", "startup_failure", "timed_out", "action_required"}
KEYS = ("startup_failures", "red_main", "red_rounds", "macos_queue_wait_min",
        "linux_actions_min", "macos_actions_min")
RUN_FIELDS = "{total_count, rows: [.workflow_runs[] | {id,path,event,head_branch,head_sha,conclusion}]}"
JOB_FIELDS = "{total_count, rows: [.jobs[] | {id,name,labels,status,conclusion,created_at,started_at,completed_at}]}"


def _page(path, fields, page):
    value = json.loads(watchdog.run("api", f"{path}&per_page=100&page={page}", "--jq", fields))
    if type(value["total_count"]) is not int or value["total_count"] < 0 or not isinstance(value["rows"], list):
        raise ValueError("Invalid Actions page")
    return value["total_count"], value["rows"]


def _rows(path, fields, first):
    count, rows = first
    for page in range(2, (count + 99) // 100 + 1):
        new_count, more = _page(path, fields, page)
        if new_count != count:
            raise ValueError("Actions pages changed")
        rows.extend(more)
    if (len(rows) != count or any(type(row["id"]) is not int or row["id"] <= 0 for row in rows)
            or len({row["id"] for row in rows}) != count):
        raise ValueError("Incomplete Actions pages")
    return rows


def _runs(repo, start, end):
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    query = urlencode({"created": f"{start:{fmt}}..{end:{fmt}}"})
    path = f"repos/{repo}/actions/runs?{query}"
    first = _page(path, RUN_FIELDS, 1)
    if first[0] < 1000:
        return _rows(path, RUN_FIELDS, first)
    if start == end:
        raise ValueError("Actions search limit at one second")
    mid = start + timedelta(seconds=int((end - start).total_seconds()) // 2)
    return _runs(repo, start, mid) + _runs(repo, mid + timedelta(seconds=1), end)


def _minutes(job, start, end):
    try:
        delta = watchdog.timestamp(job[end]) - watchdog.timestamp(job[start])
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    seconds = delta.total_seconds()
    return seconds / 60 if seconds >= 0 else None


def _platform(labels):
    for label in labels or []:
        if not isinstance(label, str):
            continue
        label = label.lower()
        if label == "macos" or label.startswith(("macos-", "xcode-")):
            return "macos"
        if label in {"linux", "ubuntu"} or label.startswith("ubuntu-"):
            return "linux"
        if label == "windows" or label.startswith("windows-"):
            return "windows"
    return None


def _action_keys(path):
    if path in LINUX_ONLY:
        return ("linux_actions_min",)
    if path in MACOS_ONLY:
        return ("macos_actions_min",)
    return ("linux_actions_min", "macos_actions_min")


def _red_main(main):
    coverage = {}
    failures = 0
    for r in main:
        if r["event"] != "push":
            continue
        if not r["head_sha"]:
            return None
        paths = coverage.setdefault(r["head_sha"], set())
        if r["path"] in REQUIRED:
            if r["conclusion"] not in RED | {"success"}:
                return None
            paths.add(r["path"])
            failures += r["conclusion"] in RED
    return failures if coverage and all(paths == REQUIRED.keys() for paths in coverage.values()) else None


def collect(repo, day):
    """Count runs created on day; PR attribution uses head SHAs observed on that day's PR runs."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo) or any(
        part in {".", ".."} for part in repo.split("/")
    ):
        raise ValueError("Invalid repository")
    start = datetime.combine(day, time.min, timezone.utc)
    result = dict.fromkeys(KEYS, 0)
    try:
        runs = _runs(repo, start, start + timedelta(days=1, seconds=-1))
    except (RuntimeError, ValueError, KeyError):
        return dict.fromkeys(KEYS)
    pr_shas = {r["head_sha"] for r in runs if r["event"] == "pull_request" and r["head_sha"]}
    main = [r for r in runs if r["head_branch"] == "main" and r["event"] != "pull_request"]
    result["startup_failures"] = sum(r["conclusion"] == "startup_failure" for r in main)
    if any(not r["conclusion"] for r in main):
        result["startup_failures"] = None
    result["red_main"] = _red_main(main)

    failed, unresolved, waits, gaps = set(), set(), [], set()
    totals = {"linux": 0.0, "macos": 0.0}
    for r in runs:
        path, sha = r["path"], r["head_sha"]
        pr = sha in pr_shas or r["event"] == "pull_request"
        actions = pr or path == PLANNER
        if not actions and path in LINUX_ONLY:
            continue
        if actions and not r["conclusion"]:
            gaps.update(_action_keys(path))
        endpoint = f"repos/{repo}/actions/runs/{r['id']}/jobs?filter=all"
        try:
            jobs = _rows(endpoint, JOB_FIELDS, _page(endpoint, JOB_FIELDS, 1))
        except (RuntimeError, ValueError, KeyError):
            if actions:
                gaps.update(_action_keys(path))
            if path not in LINUX_ONLY:
                gaps.add("macos_queue_wait_min")
            if pr and path in REQUIRED:
                unresolved.add(sha)
            continue
        if pr and path in REQUIRED and not r["conclusion"]:
            unresolved.add(sha)
        for job in jobs:
            if pr and path in REQUIRED and job["name"] == REQUIRED[path] and job["conclusion"] in RED:
                if sha:
                    failed.add(sha)
                else:
                    gaps.add("red_rounds")
            if job["conclusion"] == "skipped":
                continue
            platform = _platform(job.get("labels"))
            if actions:
                if not platform:
                    gaps.update(_action_keys(path))
                elif platform in totals:
                    duration = _minutes(job, "started_at", "completed_at")
                    if duration is None:
                        gaps.add(platform + "_actions_min")
                    else:
                        totals[platform] += duration
            if not job.get("status") and path not in LINUX_ONLY and platform in (None, "macos"):
                gaps.add("macos_queue_wait_min")
            elif job.get("status") == "completed":
                if platform == "macos":
                    wait = _minutes(job, "created_at", "started_at")
                    if wait is None:
                        gaps.add("macos_queue_wait_min")
                    else:
                        waits.append(wait)
                elif not platform and path not in LINUX_ONLY:
                    gaps.add("macos_queue_wait_min")
    result["red_rounds"] = None if unresolved - failed else len(failed)
    result["macos_queue_wait_min"] = round(median(waits), 2) if waits else None
    for platform, duration in totals.items():
        result[platform + "_actions_min"] = round(duration, 2)
    return result | dict.fromkeys(gaps)
