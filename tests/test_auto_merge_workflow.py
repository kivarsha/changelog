import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/factory-auto-merge.yml"
SHA = "a" * 40
ARM = f"pr merge 7 --repo kivarsha/changelog --auto --merge --match-head-commit {SHA}"
READY = "pr ready 7 --repo kivarsha/changelog"
WORK = [
    {"event": event, "created_at": f"2026-01-01T00:0{i}:00Z",
     "performed_via_github_app": {"id": 1143301}}
    for i, event in enumerate(("copilot_work_started", "copilot_work_finished"))
]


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
        event_pull_requests=None, associated_prs=None, failed_merge_state=None, timeline=None,
        checks=None, required=("ci-core", "ci-ios"), after_checks=None, after_ready=None,
        next_timeline=None, inline_comments=(), check_runs=None,
    ):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pull.json").write_text(json.dumps(pull))
            (root / "after.json").write_text(json.dumps(failed_merge_state or pull))
            (root / "associated.json").write_text(json.dumps(associated_prs or [{"number": 7}]))
            (root / "timeline.json").write_text(json.dumps([timeline or []]))
            (root / "inline.json").write_text(json.dumps([inline_comments]))
            if next_timeline is not None:
                (root / "next-timeline.json").write_text(json.dumps([next_timeline]))
            for name, value in (("after-checks", after_checks), ("after-ready", after_ready)):
                if value is not None:
                    (root / name).write_text(json.dumps(value))
            (root / "rules.json").write_text(json.dumps([[{
                "type": "required_status_checks",
                "parameters": {"required_status_checks": [{"context": name, "integration_id": 1} for name in required]},
            }]]))
            (root / "runs.json").write_text(json.dumps([{"check_runs": check_runs if check_runs is not None else [
                {"name": name, "app": {"id": 1}, "status": "completed", "conclusion": "success"}
                for name in required
            ]}]))
            (root / "checks.json").write_text(json.dumps(checks if checks is not None else [
                {"name": "ci-core", "state": "SUCCESS"}, {"name": "ci-ios", "state": "SUCCESS"},
            ]))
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
                "      *\"--paginate --slurp repos/$GH_REPO/rules/branches/main\") cat \"$FIXTURE_ROOT/rules.json\" ;;\n"
                f"      *\"commits/{SHA}/check-runs?filter=latest&per_page=100\") cat \"$FIXTURE_ROOT/runs.json\" ;;\n"
                "      *\"pulls/7/comments?per_page=100\") cat \"$FIXTURE_ROOT/inline.json\" ;;\n"
                "      *\"commits/\"*\"/pulls\"*) jq -r '.[].number' \"$FIXTURE_ROOT/associated.json\" ;;\n"
                "      *\"pulls?state=open\"*) printf '7\\n' ;;\n"
                "      *\"--paginate --slurp repos/$GH_REPO/issues/7/timeline?per_page=100\") cat \"$FIXTURE_ROOT/timeline.json\" ;;\n"
                "      *\"pulls/7\"*) if [ -f \"$FIXTURE_ROOT/failed\" ]; then cat \"$FIXTURE_ROOT/after.json\"; "
                "elif [ -f \"$FIXTURE_ROOT/ready\" ]; then jq '.draft = false' \"$FIXTURE_ROOT/pull.json\"; "
                "else cat \"$FIXTURE_ROOT/pull.json\"; fi ;;\n"
                "      *) echo \"unmatched API: $*\" >&2; exit 1 ;;\n"
                "    esac ;;\n"
                "  pr) shift; if [ \"$1\" = checks ]; then "
                "[ \"$*\" = \"checks 7 --repo $GH_REPO --required --json name,state\" ] || exit 1; "
                "cd \"$FIXTURE_ROOT\" || exit 1; "
                "if [ -f after-checks ]; then mv after-checks pull.json; fi; "
                "if [ -f next-timeline.json ]; then mv next-timeline.json timeline.json; fi; "
                "cat checks.json; exit 0; fi; "
                "printf 'pr %s\\n' \"$*\" >> \"$FIXTURE_ROOT/calls\"; "
                "if [ \"$1\" = ready ]; then cd \"$FIXTURE_ROOT\" || exit 1; touch ready; "
                "if [ -f after-ready ]; then mv after-ready pull.json; fi; exit 0; fi; "
                "if [ \"$FAIL_MERGE\" = true ]; then touch \"$FIXTURE_ROOT/failed\"; exit 1; fi ;;\n"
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
        self.assertEqual(calls, [ARM])

        status, calls = self.execute(self.eligible_pull(), run_sha="b" * 40)
        self.assertEqual(status, 0)
        self.assertEqual(calls, [])

    def test_falls_back_to_live_pull_requests_by_head_sha(self):
        status, calls = self.execute(self.eligible_pull(), event_pull_requests=[])
        self.assertEqual(status, 0)
        self.assertEqual(calls, [ARM])

    def test_schedule_sweeps_open_pull_requests(self):
        for event in ("schedule", "workflow_dispatch"):
            status, calls = self.execute(self.eligible_pull(), event_name=event)
            self.assertEqual(status, 0)
            self.assertEqual(calls, [ARM])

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
            ARM,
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

    def test_completed_copilot_draft_requires_current_green_checks(self):
        pull = self.eligible_pull(draft=True, assignees=[{"id": 198982749}])
        timeline = WORK
        status, calls = self.execute(pull, timeline=timeline)
        self.assertEqual(status, 0)
        self.assertEqual(calls, [READY, ARM])
        for invalid in (
            [], [timeline[1]], timeline + [timeline[0] | {"created_at": "2026-01-01T00:03:00Z"}],
            [timeline[0], timeline[1] | {"created_at": timeline[0]["created_at"]}],
            timeline + [timeline[0] | {"event": "copilot_work_queued"}],
            [timeline[0], timeline[0] | {"created_at": "2026-01-01T00:00:30Z"},
             timeline[1], timeline[1] | {"created_at": "2026-01-01T00:03:00Z"}],
            timeline + [{"event": "copilot_work_started", "created_at": "2026-01-01T00:02:00Z"}],
            timeline + [{"event": "commented", "created_at": "2026-01-01T00:02:00Z",
                         "body": "@copilot please revise"}],
            timeline + [{"event": "reviewed", "submitted_at": timeline[-1]["created_at"], "body": "@copilot revise"}],
            timeline + [{"event": "convert_to_draft", "created_at": timeline[-1]["created_at"]}],
            [timeline[0], timeline[1] | {"performed_via_github_app": {"id": 1}}],
            [timeline[0], timeline[1], timeline[1]],
            [timeline[0], timeline[1], timeline[0] | {"created_at": "2026-01-01T00:00:30Z"}],
        ):
            status, calls = self.execute(pull, timeline=invalid)
            self.assertEqual((status, calls), (0, []))
        status, calls = self.execute(pull, timeline=timeline, checks=[
            {"name": "ci-core", "state": "SUCCESS"}, {"name": "ci-ios", "state": "FAILURE"},
        ])
        self.assertEqual((status, calls), (0, []))
        status, calls = self.execute(pull, timeline=timeline, checks=[{"name": "ci-core", "state": "SUCCESS"}])
        self.assertEqual((status, calls), (0, []))
        status, calls = self.execute(pull | {"assignees": []}, timeline=timeline)
        self.assertEqual((status, calls), (0, []))
        status, calls = self.execute(pull | {"labels": [{"name": "factory:halt"}]}, timeline=timeline)
        self.assertEqual((status, calls), (0, []))

    def test_requires_all_live_required_checks_and_successful_ci(self):
        pull = self.eligible_pull(draft=True, user={"id": 198982749, "type": "Bot"})
        self.assertEqual(self.execute(pull, timeline=WORK, event_name="schedule"), (0, [READY, ARM]))
        for overrides in ({"checks": []}, {"required": ()}, {"conclusion": "failure"},
                          {"required": ("ci-core", "ci-ios", "another-check")},
                          {"inline_comments": [{"updated_at": WORK[-1]["created_at"], "body": "@copilot fix"}]}):
            with self.subTest(overrides=overrides):
                self.assertEqual(self.execute(pull, timeline=WORK, **overrides), (0, []))

    def test_green_rollup_cannot_hide_queued_or_wrong_app_runs(self):
        pull = self.eligible_pull(draft=True, assignees=[{"id": 198982749}])
        core = {"name": "ci-core", "status": "completed", "conclusion": "success", "app": {"id": 1}}
        ios = core | {"name": "ci-ios"}
        for runs in ([core, ios, ios | {"status": "queued", "conclusion": None}],
                     [core, ios | {"app": {"id": 2}}]):
            self.assertEqual(self.execute(pull, timeline=WORK, check_runs=runs), (0, []))

    def test_rechecks_live_pr_and_lifecycle_around_ready(self):
        pull = self.eligible_pull(draft=True, assignees=[{"id": 198982749}])
        for change in ({"head": pull["head"] | {"sha": "b" * 40}},
                       {"labels": [{"name": "factory:halt"}]}, {"base": {"ref": "release"}}):
            with self.subTest(change=change):
                changed = pull | change
                self.assertEqual(self.execute(pull, timeline=WORK, after_checks=changed), (0, []))
                self.assertEqual(self.execute(pull, timeline=WORK, after_ready=changed), (0, [READY]))
        self.assertEqual(self.execute(pull, timeline=WORK, after_checks=pull | {"assignees": []}), (0, []))
        self.assertEqual(self.execute(pull, timeline=WORK, next_timeline=WORK + [
            WORK[0] | {"created_at": "2026-01-01T00:02:00Z"},
        ]), (0, []))


if __name__ == "__main__":
    unittest.main()
