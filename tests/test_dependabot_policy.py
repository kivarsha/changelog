import json
import os
from pathlib import Path
import subprocess
import tempfile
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

    def test_scheduled_triage_marks_grouped_major_from_pr_8_unless_decision_pending(self):
        triage = json.loads(subprocess.check_output(
            ["ruby", "-ryaml", "-rjson", "-e", 'puts JSON.generate(YAML.safe_load_file(ARGV[0]).dig("jobs", "triage"))',
             str(ROOT / ".github/workflows/factory-dependabot.yml")],
        ))
        self.assertEqual(triage["permissions"]["pull-requests"], "write")
        script = next(step["run"] for step in triage["steps"] if step.get("name") == "Classify live Dependabot updates")
        sha = "a" * 40
        pull = {"user": {"id": 49699333, "login": "dependabot[bot]"}, "state": "open", "draft": False,
                "base": {"ref": "main"}, "head": {"repo": {"full_name": "kivarsha/changelog"}, "sha": sha},
                "body": "Updates `actions/checkout` from 4.4.0 to 7.0.1\n\n"
                "Updates `actions/upload-artifact` from 4.6.2 to 7.0.2"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mock = root / "gh"
            mock.write_text(
                "#!/bin/sh\n"
                "case \"$*\" in\n"
                "  'api --paginate '*'/pulls?'*) echo 8 ;;\n"
                "  'api repos/kivarsha/changelog/pulls/8') cat \"$RUNNER_TEMP/pull.json\" ;;\n"
                "  'api --paginate --slurp '*'/issues/8/comments?'*) echo '[[]]' ;;\n"
                "  'label create '*|'issue edit '*|'issue comment '*) echo \"$*\" >> \"$RUNNER_TEMP/writes\" ;;\n"
                "  *) exit 1 ;;\n"
                "esac\n"
            )
            mock.chmod(0o755)
            env = os.environ | {"PATH": f"{root}:{os.environ['PATH']}", "RUNNER_TEMP": directory,
                                "GH_REPO": "kivarsha/changelog", "EVENT_NAME": "schedule"}
            writes = root / "writes"
            for labels in ([{"name": "needs:decision"}], []):
                with self.subTest(labels=labels):
                    writes.write_text("")
                    (root / "pull.json").write_text(json.dumps(pull | {"labels": labels}))
                    subprocess.run(["bash", "-c", script], cwd=ROOT, env=env, check=True)
                    self.assertEqual(writes.read_text().splitlines(), [] if labels else [
                        "label create factory:major-pending --color c26b00 --force",
                        "issue edit 8 --repo kivarsha/changelog --add-label factory:major-pending",
                        f"issue comment 8 --repo kivarsha/changelog --body <!-- factory-dependabot-major:v1:{sha} -->",
                    ])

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

    def test_dependabot_triage_uses_trusted_events_and_live_api_state(self):
        source = (ROOT / ".github/workflows/factory-dependabot.yml").read_text()
        self.assertNotIn("pull_request_target:", source)
        self.assertIn("workflow_run:", source)
        self.assertIn("schedule:", source)
        self.assertIn("commits/$RUN_SHA/pulls", source)
        self.assertIn('ref: main', source)
        self.assertNotIn("GH_AW_AGENT_TOKEN", source)


if __name__ == "__main__":
    unittest.main()
