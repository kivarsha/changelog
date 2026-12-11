import json
from pathlib import Path
import subprocess
import unittest

from scripts.factory.dependabot_policy import classify


ROOT = Path(__file__).resolve().parents[1]


class DependabotPolicyTests(unittest.TestCase):
    def test_classifies_patch_and_minor_as_routine(self):
        body = (
            "Updates `actions/checkout` from 4.4.0 to 4.4.1\n"
            "Updates `swift-format` from 600.0.0 to 600.1.0"
        )
        self.assertEqual(classify(body), "routine")

    def test_classifies_major_and_firebase_major_separately(self):
        self.assertEqual(classify("Updates `actions/checkout` from 4.4.0 to 7.0.1"), "major")
        self.assertEqual(classify("Updates `firebase-ios-sdk` from 10.1.0 to 11.0.0"), "firebase-major")

    def test_unrecognized_update_fails_closed(self):
        with self.assertRaises(ValueError):
            classify("Dependabot grouped an update but supplied no version transition.")

    def test_config_excludes_generated_locks_and_limits_grouped_updates(self):
        result = subprocess.run(
            ["ruby", "-ryaml", "-rjson", "-e",
             'puts JSON.generate(YAML.safe_load(File.read(ARGV[0]))["updates"])',
             str(ROOT / ".github/dependabot.yml")],
            check=True, stdout=subprocess.PIPE, text=True,
        )
        actions, swift = json.loads(result.stdout)
        self.assertIn("**/*.lock.yml", actions["exclude-paths"])
        self.assertEqual([actions["open-pull-requests-limit"], swift["open-pull-requests-limit"]], [3, 3])
        self.assertEqual(actions["cooldown"]["default-days"], 7)
        self.assertEqual(swift["cooldown"]["default-days"], 7)
        self.assertEqual(
            {kind for group in actions["groups"].values() for kind in group["update-types"]},
            {"major", "minor", "patch"},
        )
        self.assertEqual(
            {kind for group in swift["groups"].values() for kind in group["update-types"]},
            {"major", "minor", "patch"},
        )

    def test_dependabot_assignment_job_has_no_checkout_and_is_main_only(self):
        result = subprocess.run(
            ["ruby", "-ryaml", "-rjson", "-e",
             'puts JSON.generate(YAML.safe_load(File.read(ARGV[0]))["jobs"]["assign_major"])',
             str(ROOT / ".github/workflows/factory-dependabot.yml")],
            check=True, stdout=subprocess.PIPE, text=True,
        )
        job = json.loads(result.stdout)
        self.assertEqual(job["environment"], "factory")
        self.assertEqual(job["permissions"], {})
        self.assertFalse(any("checkout" in step.get("uses", "") for step in job["steps"]))
        self.assertEqual(len(job["steps"]), 1)
        self.assertIn("pr_number", job["strategy"]["matrix"])

    def test_dependabot_triage_uses_trusted_events_and_live_api_state(self):
        source = (ROOT / ".github/workflows/factory-dependabot.yml").read_text()
        self.assertNotIn("pull_request_target:", source)
        self.assertIn("workflow_run:", source)
        self.assertIn("schedule:", source)
        self.assertIn("commits/$RUN_SHA/pulls", source)
        self.assertIn('ref: main', source)


if __name__ == "__main__":
    unittest.main()
