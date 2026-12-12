import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/factory-auto-merge.yml"
SHA = "a" * 40
OTHER_SHA = "b" * 40
ARM = f"pr merge 7 --repo kivarsha/changelog --auto --merge --match-head-commit {SHA}"
DISARM = "pr merge 7 --repo kivarsha/changelog --disable-auto"
READY = "pr ready 7 --repo kivarsha/changelog"
LEGACY = {"enabled_by": {"login": "github-actions[bot]"}}
WORK = [
    {"event": event, "created_at": f"2026-01-01T00:0{i}:00Z", "performed_via_github_app": {"id": 1143301}}
    for i, event in enumerate(("copilot_work_started", "copilot_work_finished"))
]
CHECKS = [{"name": name, "state": "SUCCESS"} for name in ("ci-core", "ci-ios")]
RUNS = [{"name": item["name"], "status": "completed", "conclusion": "success", "app": {"id": 1}}
        for item in CHECKS]


class AutoMergeWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = subprocess.run(
            ["ruby", "-ryaml", "-rjson", "-e",
             'puts JSON.generate(YAML.safe_load(File.read(ARGV[0])))',
             str(WORKFLOW)], check=True, stdout=subprocess.PIPE, text=True,
        )
        workflow = json.loads(source.stdout)
        cls.workflow_run = workflow.get("on", workflow.get("true"))["workflow_run"]
        cls.job = workflow["jobs"]["enable"]
        cls.steps = {step["name"]: step for step in cls.job["steps"]}
        cls.script = cls.steps["Reconcile native auto-merge"]["run"]

    def execute(
        self, pull, *, run_sha=SHA, conclusion="success", event_name="workflow_run", run_workflow="CI",
        event_pull_requests=None, failed_merge_state=None, using_app=True,
        verified=False, timeline=WORK, inline=(), checks=CHECKS, runs=RUNS, after_checks=None,
        after_ready=None, required=("ci-core", "ci-ios"), after_disarm=None, sweep=(7,), ready_timeline=None,
        second_pull=None,
    ):
        if event_name == "workflow_run" and (
            run_workflow not in self.workflow_run["workflows"] or "completed" not in self.workflow_run["types"]
        ):
            return 0, []

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pull.json").write_text(json.dumps(pull))
            if second_pull is not None:
                (root / "pull-8.json").write_text(json.dumps(second_pull))
            (root / "after.json").write_text(json.dumps(failed_merge_state or pull))
            for name, value in {
                "timeline": [timeline], "inline": [inline], "checks": checks, "runs": [{"check_runs": runs}],
                "rules": [[{"type": "required_status_checks", "parameters": {
                    "required_status_checks": [{"context": n, "integration_id": 1} for n in required],
                }}]], "after-ready": after_ready or pull | {"draft": False},
                "after-disarm": after_disarm or pull | {"auto_merge": None},
            }.items():
                (root / name).write_text(json.dumps(value))
            if after_checks is not None:
                (root / "after-checks").write_text(json.dumps(after_checks))
            if ready_timeline is not None:
                (root / "ready-timeline").write_text(json.dumps([ready_timeline]))
            event = {}
            if event_name == "workflow_run":
                event["workflow_run"] = {
                    "name": run_workflow,
                    "pull_requests": event_pull_requests if event_pull_requests is not None else [{"number": 7}],
                    "head_sha": run_sha,
                    "conclusion": conclusion,
                }
            (root / "event.json").write_text(json.dumps(event))
            gh = root / "gh"
            gh.write_text(
                "#!/bin/sh\n"
                "cd \"$FIXTURE_ROOT\" || exit 1\n"
                "case \"$1\" in\n"
                "  api)\n"
                "    case \"$*\" in\n"
                "      *\"pulls?state=open&base=main&per_page=100\"*) printf '%s\\n' \"$SWEEP\" ;;\n"
                "      *\"issues/\"*\"/timeline?per_page=100\") cat timeline ;;\n"
                "      *\"pulls/\"*\"/comments?per_page=100\") cat inline ;;\n"
                "      *\"rules/branches/main\") cat rules ;;\n"
                f"      *\"commits/{SHA}/check-runs?filter=latest&per_page=100\"|"
                f"*\"commits/{OTHER_SHA}/check-runs?filter=latest&per_page=100\") cat runs ;;\n"
                "      *pulls/7|*pulls/8) nr=${2##*/}; if [ -f failed ]; then cat after.json; "
                "elif [ -f \"disarmed-$nr\" ]; then cat after-disarm; "
                "elif [ -f \"pull-$nr.json\" ]; then "
                "if [ -f \"ready-$nr\" ]; then jq '.draft = false' \"pull-$nr.json\"; else cat \"pull-$nr.json\"; fi; "
                "elif [ -f \"ready-$nr\" ]; then cat after-ready; else cat pull.json; fi ;;\n"
                "      *) echo \"unmatched API: $*\" >&2; exit 1 ;;\n"
                "    esac ;;\n"
                "  pr) shift; if [ \"$1\" = checks ]; then [ ! -f after-checks ] || mv after-checks pull.json; "
                "cat checks; exit 0; fi; printf 'pr %s\\n' \"$*\" >> calls; "
                "if [ \"$FAIL_MERGE\" = true ]; then touch failed; exit 1; fi; "
                "case \"$*\" in ready*) touch \"ready-$2\"; [ ! -f ready-timeline ] || mv ready-timeline timeline ;; "
                "*--disable-auto) touch \"disarmed-$2\" ;; esac ;;\n"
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
                "USING_APP": str(using_app).lower(), "MIGRATION_VERIFIED": str(verified).lower(),
                "SWEEP": "\n".join(map(str, sweep)),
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

    def test_sweep_arms_the_live_head_even_when_trigger_is_stale(self):
        status, calls = self.execute(self.eligible_pull())
        self.assertEqual(status, 0)
        self.assertEqual(calls, [ARM])

        status, calls = self.execute(self.eligible_pull(), run_sha=OTHER_SHA, conclusion="failure")
        self.assertEqual(status, 0)
        self.assertEqual(calls, [ARM])

    def test_ios_completion_readies_and_arms_draft_after_ci(self):
        pull = self.eligible_pull(draft=True, assignees=[{"id": 198982749}])
        pending_checks = [CHECKS[0], CHECKS[1] | {"state": "IN_PROGRESS"}]
        pending_runs = [RUNS[0], RUNS[1] | {"status": "in_progress", "conclusion": None}]
        self.assertEqual(self.execute(pull, checks=pending_checks, runs=pending_runs), (0, []))

        for event_pull_requests in ([{"number": 7}], []):
            with self.subTest(event_pull_requests=event_pull_requests):
                self.assertEqual(self.execute(pull, run_workflow="CI iOS", event_pull_requests=event_pull_requests),
                                 (0, [READY, ARM]))

    def test_surviving_completion_reconciles_both_open_prs(self):
        pull = self.eligible_pull(draft=True, assignees=[{"id": 198982749}])
        second = pull | {"head": pull["head"] | {"sha": OTHER_SHA}}
        # PR 7's pending completion was replaced by PR 8's. Only PR 8's event runs.
        self.assertEqual(self.execute(pull, run_workflow="CI iOS", run_sha=OTHER_SHA,
                                      event_pull_requests=[{"number": 8}], sweep=(7, 8), second_pull=second),
                         (0, [READY, ARM, READY.replace(" 7 ", " 8 "),
                              ARM.replace(" 7 ", " 8 ").replace(SHA, OTHER_SHA)]))
        self.assertEqual(self.execute(pull, run_workflow="CI iOS", run_sha=OTHER_SHA, conclusion="failure",
                                      event_pull_requests=[{"number": 8}], sweep=(7, 8),
                                      second_pull=second | {"draft": False, "auto_merge": LEGACY}),
                         (0, [READY, ARM, DISARM.replace(" 7 ", " 8 ")]))

    def test_schedule_sweeps_open_pull_requests(self):
        for event in ("schedule", "workflow_dispatch"):
            status, calls = self.execute(self.eligible_pull(), event_name=event)
            self.assertEqual(status, 0)
            self.assertEqual(calls, [ARM])

    def test_failed_ci_does_not_enable_auto_merge(self):
        status, calls = self.execute(self.eligible_pull(), conclusion="failure")
        self.assertEqual(status, 0)
        self.assertEqual(calls, [])

    def test_migrates_one_legacy_arm_only_with_verified_working_app(self):
        pull = self.eligible_pull(auto_merge=LEGACY)
        for options in ({"verified": False}, {"verified": True, "using_app": False}):
            self.assertEqual(self.execute(pull, **options), (0, []))
            self.assertEqual(self.execute(pull, conclusion="failure", **options), (0, [DISARM]))
        for login in ("owner", "factory-app[bot]"):
            self.assertEqual(self.execute(self.eligible_pull(auto_merge={"enabled_by": {"login": login}}),
                                          verified=True), (0, []))
        self.assertEqual(self.execute(pull, event_name="schedule", verified=True, sweep=(7, 8)),
                         (0, [DISARM, ARM]))
        self.assertEqual(self.execute(pull, verified=True, after_disarm=self.eligible_pull(
            labels=[{"name": "factory:halt"}])), (0, [DISARM]))

    def test_halt_disables_existing_auto_merge(self):
        status, calls = self.execute(self.eligible_pull(
            labels=[{"name": "factory:halt"}],
            auto_merge={"enabled_at": "2026-01-01T00:00:00Z"},
        ))
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --disable-auto"])

    def test_merge_race_only_ignores_failures_when_pull_is_closed(self):
        pull = self.eligible_pull(auto_merge=LEGACY)
        status, calls = self.execute(pull, verified=True, failed_merge_state=pull | {"state": "closed"})
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --disable-auto"])

        status, calls = self.execute(pull, verified=True, failed_merge_state=pull)
        self.assertNotEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --disable-auto"])

    def test_uses_trusted_events_without_pull_request_target_or_checkout(self):
        source = WORKFLOW.read_text()
        self.assertNotIn("pull_request_target:", source)
        self.assertIn("workflow_run:", source)
        self.assertIn("schedule:", source)
        self.assertNotIn("actions/checkout", source)

    def test_fallback_is_visible_and_usable(self):
        self.assertTrue(self.steps["Mint factory write token"]["continue-on-error"])
        step = self.steps["Warn on factory token fallback"]
        self.assertEqual(step["if"], "steps.app-token.outputs.token == ''")
        self.assertIn("::warning::", step["run"])
        env = self.steps["Reconcile native auto-merge"]["env"]
        self.assertEqual(env["GH_TOKEN"], "${{ steps.app-token.outputs.token || github.token }}")
        self.assertEqual(self.execute(self.eligible_pull(), using_app=False), (0, [ARM]))

    def test_only_completed_authorized_drafts_mark_ready(self):
        pull = self.eligible_pull(draft=True, assignees=[{"id": 198982749}])
        self.assertEqual(self.execute(pull), (0, [READY, ARM]))
        self.assertEqual(self.execute(pull | {"assignees": []}), (0, []))
        self.assertEqual(self.execute(pull | {"title": "Blocked: storage"}), (0, []))
        for label in ("factory:parked", "needs:decision", "factory:rejected"):
            self.assertEqual(self.execute(pull | {"labels": [{"name": label}]}), (0, []))
        self.assertEqual(self.execute(pull | {"draft": False, "title": "Blocked: storage",
                                               "auto_merge": LEGACY}), (0, [DISARM]))
        for change in ({"title": "Blocked: storage"}, {"head": pull["head"] | {"sha": "b" * 40}},
                       {"assignees": []}, {"labels": [{"name": "factory:halt"}]}):
            with self.subTest(change=change):
                self.assertEqual(self.execute(pull, after_checks=pull | change), (0, []))
                self.assertEqual(self.execute(pull, after_ready=pull | change | {"draft": False}), (0, [READY]))

    def test_ambiguous_session_or_non_green_required_checks_keep_draft(self):
        pull = self.eligible_pull(draft=True, user={"id": 198982749, "type": "Bot"})
        mention = {"event": "reviewed", "submitted_at": WORK[-1]["created_at"], "body": "@copilot revise"}
        for options in (
            {"timeline": WORK[:1]}, {"timeline": WORK + [mention]},
            {"timeline": WORK + [{"event": "convert_to_draft", "created_at": WORK[-1]["created_at"]}]},
            {"timeline": [WORK[0], WORK[1] | {"performed_via_github_app": {"id": 1}}]},
            {"inline": [mention | {"updated_at": WORK[-1]["created_at"]}]},
            {"conclusion": "failure"}, {"checks": CHECKS[:1]}, {"required": ("ci-core", "ci-ios", "extra")},
            {"runs": RUNS + [RUNS[1] | {"status": "queued"}]},
            {"runs": [RUNS[0], RUNS[1] | {"app": {"id": 2}}]},
        ):
            with self.subTest(options=options):
                self.assertEqual(self.execute(pull, **options), (0, []))

    def test_new_request_after_ready_blocks_later_sweeps_and_disarms_existing_request(self):
        pull = self.eligible_pull(assignees=[{"id": 198982749}])
        pending = WORK + [{"event": "commented", "created_at": "2026-01-01T00:02:00Z", "body": "@copilot revise"}]
        self.assertEqual(self.execute(pull | {"draft": True}, ready_timeline=pending), (0, [READY]))
        for timeline in (pending, WORK + [WORK[0] | {"created_at": "2026-01-01T00:03:00Z"}]):
            self.assertEqual(self.execute(pull, timeline=timeline, event_name="schedule"), (0, []))
            self.assertEqual(self.execute(pull | {"auto_merge": LEGACY}, timeline=timeline), (0, [DISARM]))
        self.assertEqual(self.execute(pull | {"assignees": []}, timeline=[], event_name="schedule"), (0, [ARM]))


if __name__ == "__main__":
    unittest.main()
