import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/factory-auto-merge.yml"
SHA = "a" * 40
BASE = "b" * 40
NAMES = ["factory/invariants", "factory/privacy", "factory/plan-scope", "factory/review"]
DISABLE = "pr merge 7 --repo kivarsha/changelog --disable-auto"


def rules(pins):
    return [[{"type": "required_status_checks", "parameters": {
        "required_status_checks": [{"context": name, "integration_id": pin} for name, pin in pins],
    }}]]


def bound_runs():
    return {
        name: {"total_count": 1, "check_runs": [{
            "name": name, "app": {"id": 123}, "head_sha": SHA, "conclusion": "success",
            "status": "completed", "external_id": f"factory:v1:7:{BASE}:{SHA}",
        }]} for name in NAMES
    }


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
        event_pull_requests=None, associated_prs=None, failed_merge_state=None,
        rule_pages=None, runs=None, live=None, merge_state="CLEAN", after_enable=None,
    ):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pull.json").write_text(json.dumps(pull))
            (root / "live.json").write_text(json.dumps(live or (pull | {"auto_merge": None})))
            (root / "after-enable.json").write_text(json.dumps(after_enable or (pull | {"state": "closed"})))
            (root / "merge-state.json").write_text(json.dumps({
                "mergeStateStatus": merge_state, "baseRefOid": BASE, "headRefOid": SHA,
            }))
            (root / "rules.json").write_text(json.dumps(
                rules([("ci-ios", 15368), ("ci-core", 15368)]) if rule_pages is None else rule_pages))
            (root / "runs.json").write_text(json.dumps(runs))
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
                "      *rules/branches/main) cat \"$FIXTURE_ROOT/rules.json\" ;;\n"
                "      'api apps/github-actions') echo '{\"id\":15368}' ;;\n"
                "      *'/check-runs?check_name=factory/'*'&app_id=123&filter=latest&per_page=100') "
                "        name=${2#*check_name=}; name=${name%%&*}; jq -ec --arg n \"$name\" '.[$n]' \"$FIXTURE_ROOT/runs.json\" ;;\n"
                "      *\"commits/\"*\"/pulls\"*) jq -r '.[].number' \"$FIXTURE_ROOT/associated.json\" ;;\n"
                "      *\"pulls?state=open\"*) printf '7\\n' ;;\n"
                "      *\"pulls/\"*) if [ -f \"$FIXTURE_ROOT/failed\" ]; then cat \"$FIXTURE_ROOT/after.json\"; "
                "elif [ -f \"$FIXTURE_ROOT/enabled\" ]; then cat \"$FIXTURE_ROOT/after-enable.json\"; "
                "elif [ -f \"$FIXTURE_ROOT/fetched\" ]; then cat \"$FIXTURE_ROOT/live.json\"; "
                "else touch \"$FIXTURE_ROOT/fetched\"; cat \"$FIXTURE_ROOT/pull.json\"; fi ;;\n"
                "      *) echo \"unmatched API: $*\" >&2; exit 1 ;;\n"
                "    esac ;;\n"
                "  pr) shift; if [ \"$1\" = view ]; then cat \"$FIXTURE_ROOT/merge-state.json\"; exit; fi; "
                "printf 'pr %s\\n' \"$*\" >> \"$FIXTURE_ROOT/calls\"; "
                "case \"$*\" in *'--match-head-commit'*) touch \"$FIXTURE_ROOT/enabled\";; esac; "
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
            "state": "open", "base": {"ref": "main", "sha": BASE}, "head": {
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

    def hardened(self, **kwargs):
        return self.execute(
            self.eligible_pull(auto_merge={"enabled_by": "owner"}), event_name=kwargs.pop("event_name", "schedule"),
            rule_pages=kwargs.pop("rule_pages", rules(zip(NAMES, [123] * 4))),
            runs=kwargs.pop("runs", bound_runs()), **kwargs,
        )

    def test_active_rules_merge_bound_pr_immediately_with_expected_head(self):
        status, calls = self.hardened()
        self.assertEqual(status, 0)
        self.assertEqual(calls, [
            DISABLE, f"pr merge 7 --repo kivarsha/changelog --auto --merge --match-head-commit {SHA}",
        ])

    def test_second_pr_on_same_head_cannot_reuse_bound_results(self):
        status, calls = self.hardened(event_name="workflow_run", event_pull_requests=[{"number": 8}])
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 8 --repo kivarsha/changelog --disable-auto"])

    def test_incomplete_ambiguous_or_untrusted_rules_withdraw_request(self):
        for pins in ([(NAMES[0], 123)], list(zip(NAMES, [123, 123, 123, 124])),
                     list(zip(NAMES, [15368] * 4)), list(zip(NAMES, [None] * 4)),
                     list(zip(NAMES, [123] * 4)) + [(NAMES[0], 123)]):
            with self.subTest(pins=pins):
                status, calls = self.hardened(rule_pages=rules(pins))
                self.assertNotEqual(status, 0)
                self.assertEqual(calls, [DISABLE])
        status, calls = self.hardened(rule_pages={"message": "unavailable"})
        self.assertNotEqual(status, 0)
        self.assertEqual(calls, [DISABLE])

    def test_active_rules_withdraw_request_on_missing_invalid_or_stale_runs(self):
        name = NAMES[-1]
        for fields in ({"app": {"id": 124}}, {"head_sha": "c" * 40}, {"conclusion": "failure"},
                       {"external_id": f"factory:v1:7:{SHA}:{SHA}"}, {"status": "in_progress"}):
            with self.subTest(fields=fields):
                runs = bound_runs()
                runs[name]["check_runs"][0].update(fields)
                self.assertEqual(self.hardened(runs=runs), (0, [DISABLE]))
        for response in ({"check_runs": [], "total_count": 0}, {"check_runs": [], "total_count": 2}):
            self.assertEqual(self.hardened(runs=bound_runs() | {name: response}), (0, [DISABLE]))
        status, calls = self.hardened(runs={})
        self.assertNotEqual(status, 0)
        self.assertEqual(calls, [DISABLE])

    def test_active_rules_recheck_live_revision_and_eligibility(self):
        for fields in ({"base": {"ref": "main", "sha": "c" * 40}}, {"labels": [{"name": "factory:halt"}]}):
            with self.subTest(fields=fields):
                self.assertEqual(self.hardened(live=self.eligible_pull(**fields)), (0, [DISABLE]))
        for state in ("BLOCKED", "BEHIND", "UNKNOWN"):
            self.assertEqual(self.hardened(merge_state=state), (0, [DISABLE]))

    def test_merge_that_ends_up_queued_is_withdrawn(self):
        status, calls = self.hardened(after_enable=self.eligible_pull(auto_merge={"enabled_by": "owner"}))
        self.assertEqual(status, 0)
        self.assertEqual(calls, [
            DISABLE, f"pr merge 7 --repo kivarsha/changelog --auto --merge --match-head-commit {SHA}", DISABLE,
        ])


if __name__ == "__main__":
    unittest.main()
