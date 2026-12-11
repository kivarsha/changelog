import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/factory-auto-merge.yml"
SHA = "a" * 40


class AutoMergeWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = subprocess.run(
            ["ruby", "-ryaml", "-rjson", "-e",
             'puts JSON.generate(YAML.safe_load(File.read(ARGV[0]))["jobs"]["enable"]["steps"][0]["run"])',
             str(WORKFLOW)], check=True, stdout=subprocess.PIPE, text=True,
        )
        cls.script = json.loads(source.stdout)

    def execute(
        self, pull, *, run_sha=SHA, conclusion="success", event_name="workflow_run",
        event_pull_requests=None, associated_prs=None, failed_merge_state=None, watchdog_valid=True,
    ):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pull.json").write_text(json.dumps(pull))
            (root / "after.json").write_text(json.dumps(failed_merge_state or pull))
            (root / "associated.json").write_text(json.dumps(associated_prs or [{"number": 7}]))
            event = {}
            if event_name == "workflow_run":
                event["workflow_run"] = {
                    "pull_requests": event_pull_requests if event_pull_requests is not None else [{"number": 7}],
                    "head_sha": run_sha,
                    "conclusion": conclusion,
                }
            (root / "event.json").write_text(json.dumps(event))
            gh = root / "gh"
            gh.write_text(
                "#!/bin/sh\n"
                "case \"$1\" in\n"
                "  api)\n"
                "    case \"$*\" in\n"
                "      *\"commits/\"*\"/pulls\"*) jq -r '.[].number' \"$FIXTURE_ROOT/associated.json\" ;;\n"
                "      *\"actions/runs/99\"*) printf '%s\\n' '{\"path\":\".github/workflows/factory-watchdog.yml\",\"head_branch\":\"main\",\"event\":\"schedule\",\"status\":\"completed\",\"conclusion\":\"success\"}' ;;\n"
                "      *\"pulls?state=open\"*) printf '7\\n' ;;\n"
                "      *\"pulls/7\"*) if [ -f \"$FIXTURE_ROOT/failed\" ]; then cat \"$FIXTURE_ROOT/after.json\"; else cat \"$FIXTURE_ROOT/pull.json\"; fi ;;\n"
                "      *) echo \"unmatched API: $*\" >&2; exit 1 ;;\n"
                "    esac ;;\n"
                "  pr) shift; printf 'pr %s\\n' \"$*\" >> \"$FIXTURE_ROOT/calls\"; "
                "if [ \"$FAIL_MERGE\" = true ]; then touch \"$FIXTURE_ROOT/failed\"; exit 1; fi ;;\n"
                "  run) if [ \"$WATCHDOG_VALID\" = true ]; then printf '%s\\n' "
                "'factory-metric:v1 {\"version\":1,\"action\":\"draft_created\",\"number\":7}'; fi ;;\n"
                "  *) exit 1 ;;\n"
                "esac\n"
            )
            gh.chmod(0o755)
            env = os.environ | {
                "PATH": f"{root}:{os.environ['PATH']}", "FIXTURE_ROOT": str(root),
                "GITHUB_EVENT_PATH": str(root / "event.json"),
                "GH_REPO": "kivarsha/changelog", "EVENT_NAME": event_name,
                "RUN_SHA": run_sha, "RUN_CONCLUSION": conclusion,
                "ALLOWED_AUTHORS": '["kivarsha"]',
                "FAIL_MERGE": str(failed_merge_state is not None).lower(),
                "WATCHDOG_VALID": str(watchdog_valid).lower(),
            }
            result = subprocess.run(["bash", "-c", self.script], env=env, capture_output=True, text=True)
            calls = (root / "calls").read_text().splitlines() if (root / "calls").exists() else []
            return result.returncode, calls

    def eligible_pull(self, **overrides):
        pull = {
            "state": "open", "base": {"ref": "main"}, "head": {
                "sha": SHA, "repo": {"full_name": "kivarsha/changelog"},
            },
            "draft": False, "labels": [],
            "user": {"login": "kivarsha", "type": "User", "id": 1},
            "auto_merge": None,
        }
        pull.update(overrides)
        return pull

    def test_auto_merge_is_enabled_only_for_ci_on_current_head(self):
        status, calls = self.execute(self.eligible_pull())
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --auto --merge"])

        status, calls = self.execute(self.eligible_pull(), run_sha="b" * 40)
        self.assertEqual(status, 0)
        self.assertEqual(calls, [])

    def test_falls_back_to_live_pull_requests_by_head_sha(self):
        status, calls = self.execute(self.eligible_pull(), event_pull_requests=[])
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --auto --merge"])

    def test_schedule_sweeps_open_pull_requests(self):
        for event in ("schedule", "workflow_dispatch"):
            status, calls = self.execute(self.eligible_pull(), event_name=event)
            self.assertEqual(status, 0)
            self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --auto --merge"])

    def test_failed_ci_does_not_enable_auto_merge(self):
        status, calls = self.execute(self.eligible_pull(), conclusion="failure")
        self.assertEqual(status, 0)
        self.assertEqual(calls, [])

    def test_current_head_revalidates_existing_auto_merge_after_ci(self):
        pull = self.eligible_pull(auto_merge={"enabled_at": "2026-01-01T00:00:00Z"})
        status, calls = self.execute(pull)
        self.assertEqual(status, 0)
        self.assertEqual(calls, [
            "pr merge 7 --repo kivarsha/changelog --disable-auto",
            "pr merge 7 --repo kivarsha/changelog --auto --merge",
        ])

        status, calls = self.execute(pull, conclusion="failure")
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --disable-auto"])

    def test_halt_disables_existing_auto_merge(self):
        status, calls = self.execute(self.eligible_pull(
            labels=[{"name": "factory:halt"}],
            auto_merge={"enabled_at": "2026-01-01T00:00:00Z"},
        ))
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --disable-auto"])

    def test_only_watchdog_created_actions_bot_prs_are_eligible(self):
        bot = {"login": "github-actions[bot]", "type": "Bot", "id": 41898282}
        pull = self.eligible_pull(user=bot, head={"sha": SHA, "ref": "work",
                                                  "repo": {"full_name": "kivarsha/changelog"}},
                                  body="Branch: `work`\n\n<!-- factory-watchdog:branch:v1:99 -->")
        status, calls = self.execute(pull)
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --auto --merge"])
        status, calls = self.execute(pull | {"body": "Unrelated automation"})
        self.assertEqual(status, 0)
        self.assertEqual(calls, [])
        status, calls = self.execute(pull, watchdog_valid=False)
        self.assertEqual(status, 0)
        self.assertEqual(calls, [])

    def test_merge_race_only_ignores_failures_when_pull_is_closed(self):
        pull = self.eligible_pull(auto_merge={"enabled_at": "2026-01-01T00:00:00Z"})
        status, calls = self.execute(pull, failed_merge_state=pull | {"state": "closed"})
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --disable-auto"])

        status, calls = self.execute(pull, failed_merge_state=pull)
        self.assertNotEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --disable-auto"])

    def test_uses_trusted_events_without_pull_request_target_or_checkout(self):
        source = WORKFLOW.read_text()
        self.assertNotIn("pull_request_target:", source)
        self.assertIn("workflow_run:", source)
        self.assertIn("schedule:", source)
        self.assertNotIn("actions/checkout", source)


if __name__ == "__main__":
    unittest.main()
