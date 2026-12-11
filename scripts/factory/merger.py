"""Fail-closed validation of trusted required-check evidence.

This is not a merger or merge authorization: callers must obtain a complete,
authenticated GitHub API response and establish that the configured App IDs
belong to the dedicated check Apps. Durable grant consumption and atomic base
validation are not provided here.
"""

import re


REQUIRED_CHECKS = (
    "ci-core",
    "ci-ios",
    "factory/plan-scope",
    "factory/privacy",
)
_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")


def trusted_checks_pass(*, head_sha, trusted_app_ids, check_runs, complete):
    """Validate one successful, App-sourced run per required check at head_sha.

    ``trusted_app_ids`` must come from protected, owner-verified policy.
    ``ci-core`` and ``ci-ios`` share one dedicated CI App; scope and privacy
    each use a different dedicated App. ``complete`` must only be true after
    the caller has fetched every API page.
    """
    try:
        if (
            not isinstance(head_sha, str)
            or not _SHA.fullmatch(head_sha)
            or complete is not True
            or not isinstance(trusted_app_ids, dict)
            or set(trusted_app_ids) != set(REQUIRED_CHECKS)
            or not isinstance(check_runs, list)
        ):
            return False

        ci_app = trusted_app_ids["ci-core"]
        scope_app = trusted_app_ids["factory/plan-scope"]
        privacy_app = trusted_app_ids["factory/privacy"]
        if (
            trusted_app_ids["ci-ios"] != ci_app
            or any(
                type(app_id) is not int or app_id <= 0
                for app_id in (ci_app, scope_app, privacy_app)
            )
        ):
            return False
        if len({ci_app, scope_app, privacy_app}) != 3:
            return False

        matches = {name: 0 for name in REQUIRED_CHECKS}
        for run in check_runs:
            if not isinstance(run, dict):
                return False
            name, run_sha = run.get("name"), run.get("head_sha")
            if not isinstance(name, str) or not isinstance(run_sha, str):
                return False
            if name not in matches or run_sha != head_sha:
                continue
            app = run.get("app")
            if (
                not isinstance(app, dict)
                or type(app.get("id")) is not int
                or app["id"] != trusted_app_ids[name]
                or run.get("status") != "completed"
                or run.get("conclusion") != "success"
            ):
                return False
            matches[name] += 1

        return all(count == 1 for count in matches.values())
    except (AttributeError, TypeError, ValueError):
        return False
