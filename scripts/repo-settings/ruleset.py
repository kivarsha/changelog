"""Build or verify the source-pinned factory-main ruleset. JSON in, JSON out."""

import copy
import json
import sys


def desired(existing, actions, factory):
    if not (actions.isascii() and actions.isdecimal() and factory.isascii() and factory.isdecimal()):
        raise ValueError("Invalid App IDs")
    actions, factory = int(actions), int(factory)
    if min(actions, factory) < 1 or actions == factory:
        raise ValueError("Two distinct positive App IDs required")
    conditions = {"ref_name": {"include": ["refs/heads/main"], "exclude": []}}
    if existing is not None and (
        existing["name"] != "factory-main" or existing["target"] != "branch"
        or existing["conditions"] != conditions
    ):
        raise ValueError("Unexpected ruleset target; review manually")
    rules = [] if existing is None else [
        {key: copy.deepcopy(rule[key]) for key in ("type", "parameters") if key in rule}
        for rule in existing["rules"]
    ]
    index = {rule["type"]: rule for rule in rules}
    if len(index) != len(rules):
        raise ValueError("Ambiguous rules; review manually")
    for kind in ("deletion", "non_fast_forward", "pull_request"):
        if kind not in index:
            rule = {"type": kind}
            if kind == "pull_request":
                rule["parameters"] = {
                    "required_approving_review_count": 0, "dismiss_stale_reviews_on_push": False,
                    "require_code_owner_review": False, "require_last_push_approval": False,
                    "required_review_thread_resolution": False,
                }
            rules.append(rule)
    if "required_status_checks" not in index:
        index["required_status_checks"] = {"type": "required_status_checks", "parameters": {
            "required_status_checks": [],
        }}
        rules.append(index["required_status_checks"])
    params = index["required_status_checks"]["parameters"]
    params["strict_required_status_checks_policy"] = True
    # Never permit a new branch to skip its required checks.
    if "do_not_enforce_on_create" in params:
        params["do_not_enforce_on_create"] = False
    checks = params["required_status_checks"]
    sources = {"ci-core": actions, "ci-ios": actions}
    sources.update({f"factory/{name}": factory for name in ("invariants", "privacy", "plan-scope", "review")})
    for name, app_id in sources.items():
        found = [check for check in checks if check["context"] == name]
        if len(found) > 1:
            raise ValueError("Ambiguous check source; review manually")
        if found:
            found[0]["integration_id"] = app_id
        else:
            checks.append({"context": name, "integration_id": app_id})
    return {"name": "factory-main", "target": "branch", "enforcement": "active",
            "bypass_actors": [], "conditions": conditions, "rules": rules}


def main(mode, actions, factory):
    current = json.load(sys.stdin)
    result = desired(current, actions, factory)
    if mode == "verify":
        if current is None:
            raise ValueError("Missing factory-main")
        original = [{k: r[k] for k in ("type", "parameters") if k in r} for r in current["rules"]]
        if original != result["rules"] or any(current[k] != result[k] for k in result if k != "rules"):
            raise ValueError("factory-main configuration does not match the required policy")
    elif mode == "build":
        print(json.dumps(result))
    else:
        raise ValueError("Unknown ruleset operation")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (ValueError, KeyError, TypeError) as error:
        sys.exit(f"Cannot validate ruleset: {error}")
