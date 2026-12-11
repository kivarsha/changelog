import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
APPLY = ROOT / "scripts/repo-settings/apply.sh"

FAKE_GH = r"""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
payload = sys.stdin.read() if "--input" in args else ""
with open(os.environ["MOCK_LOG"], "a") as log:
    log.write(json.dumps({"args": args, "payload": payload}) + "\n")
mode = os.environ.get("MOCK_MODE", "")
method = args[args.index("--method") + 1] if "--method" in args else "GET"
endpoint = next((arg for arg in args if arg.startswith("repos/") or arg.startswith("apps/")), "")
if method != "GET":
    sys.exit(0)
if endpoint.endswith("/actions/permissions"):
    print("selected")
elif endpoint.endswith("/actions/secrets"):
    print("0")
elif endpoint.endswith("/environments"):
    print("factory")
elif endpoint.endswith("/environments/factory"):
    print(json.dumps({"deployment_branch_policy": {
        "custom_branch_policies": True, "protected_branches": False}}))
elif endpoint.endswith("/deployment-branch-policies"):
    print(json.dumps([{"branch_policies": [{
        "name": "*" if mode == "broad" else "main", "type": "branch"}]}]))
elif endpoint == "repos/kivarsha/changelog":
    print("true" if mode == "private" else "false")
elif endpoint == "apps/github-actions":
    print("15368")
elif endpoint.endswith("/rulesets"):
    if mode == "existing-rules":
        print("123")
else:
    raise SystemExit("unexpected fake API request: " + endpoint)
"""


class RepoSettingsTests(unittest.TestCase):
    def run_apply(self, phase, mode="", **overrides):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            fake = path / "gh"
            fake.write_text(FAKE_GH)
            fake.chmod(0o755)
            log = path / "calls.jsonl"
            env = os.environ | {
                "PATH": f"{path}:{os.environ['PATH']}",
                "MOCK_LOG": str(log),
                "MOCK_MODE": mode,
            } | overrides
            result = subprocess.run(
                ["bash", str(APPLY), phase], env=env, text=True, capture_output=True
            )
            calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
            return result, calls

    def test_prepare_preserves_action_policy_and_existing_main_environment(self):
        result, calls = self.run_apply("prepare")
        self.assertEqual(result.returncode, 0, result.stderr)
        permission_write = next(
            call for call in calls
            if "repos/kivarsha/changelog/actions/permissions" in call["args"]
            and "PUT" in call["args"]
        )
        self.assertIn("allowed_actions=selected", permission_write["args"])
        self.assertFalse(any("POST" in call["args"] for call in calls))

    def test_prepare_rejects_an_existing_broad_environment(self):
        result, _ = self.run_apply("prepare", "broad")
        self.assertNotEqual(result.returncode, 0)

    def test_public_phase_refuses_private_repo(self):
        result, calls = self.run_apply("public", "private")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any("PUT" in call["args"] or "PATCH" in call["args"] for call in calls))

    def test_public_phase_uses_six_month_interaction_limit(self):
        result, calls = self.run_apply("public")
        self.assertEqual(result.returncode, 0, result.stderr)
        interaction = next(call for call in calls if "repos/kivarsha/changelog/interaction-limits" in call["args"])
        self.assertIn("limit=collaborators_only", interaction["args"])
        self.assertIn("expiry=six_months", interaction["args"])

    def test_rules_pin_apps_and_never_grant_bypass(self):
        result, calls = self.run_apply(
            "rules", FACTORY_APP_ID="100"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        write = next(call for call in calls if "POST" in call["args"])
        payload = json.loads(write["payload"])
        self.assertEqual(payload["bypass_actors"], [])
        status_rule = next(rule for rule in payload["rules"] if rule["type"] == "required_status_checks")
        self.assertTrue(status_rule["parameters"]["strict_required_status_checks_policy"])
        checks = status_rule["parameters"]["required_status_checks"]
        self.assertEqual({check["context"]: check["integration_id"] for check in checks}, {
            "ci-core": 15368, "ci-ios": 15368,
            "factory/plan-scope": 100, "factory/privacy": 100,
        })

    def test_rules_reject_shared_actions_issuer(self):
        result, calls = self.run_apply(
            "rules", FACTORY_APP_ID="15368"
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any("POST" in call["args"] or "PUT" in call["args"] for call in calls))

    def test_rules_update_existing_ruleset(self):
        result, calls = self.run_apply("rules", "existing-rules", FACTORY_APP_ID="100")
        self.assertEqual(result.returncode, 0, result.stderr)
        write = next(call for call in calls if "PUT" in call["args"])
        self.assertIn("repos/kivarsha/changelog/rulesets/123", write["args"])
        rules = json.loads(write["payload"])["rules"]
        checks = next(rule for rule in rules if rule["type"] == "required_status_checks")
        self.assertTrue(checks["parameters"]["strict_required_status_checks_policy"])
        self.assertEqual(len(checks["parameters"]["required_status_checks"]), 4)

    def test_auto_merge_refuses_private_repo(self):
        result, calls = self.run_apply("auto-merge", "private")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any("PATCH" in call["args"] for call in calls))


if __name__ == "__main__":
    unittest.main()
