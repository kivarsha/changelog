import os
import subprocess
import unittest

from tests.test_assignment_isolation import WORKFLOWS, load_workflow


class CIConcurrencyTests(unittest.TestCase):
    def test_required_jobs_can_stop_on_cancellation(self):
        ci = load_workflow(WORKFLOWS / "ci.yml")["jobs"]
        ios = load_workflow(WORKFLOWS / "ci-ios.yml")["jobs"]
        for job in (ci["ci-preflight"], ci["ci-core"], ios["ci-ios"]):
            self.assertEqual(job["if"], "${{ !cancelled() }}")
        self.assertEqual(ci["ci-core"]["needs"], "ci-preflight")
        require = next(step for step in ci["ci-core"]["steps"] if step.get("name") == "Require preflight")
        self.assertEqual(require["run"], 'test "$PREFLIGHT_RESULT" = success')

    def test_branch_name_warning_is_advisory_and_scoped_to_prs(self):
        steps = load_workflow(WORKFLOWS / "ci.yml")["jobs"]["ci-preflight"]["steps"]
        step = next(item for item in steps if item.get("name") == "Check branch name")
        self.assertEqual(step["if"], "github.event_name == 'pull_request'")
        for branch, warning in (
            ("feat/show-version", False),
            ("infra/ci", False),
            ("copilot/show-app-version", False),
            ("dependabot/github_actions/example", False),
            ("factory-watchdog", True),
            ("fix/Not-kebab", True),
            ("feat/more/paths", True),
        ):
            with self.subTest(branch=branch):
                result = subprocess.run(
                    ["bash", "-e", "-c", step["run"]], env=os.environ | {"HEAD_REF": branch},
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0)
                self.assertEqual("::warning::" in result.stdout, warning)

    def test_only_pr_runs_cancel_and_other_runs_have_unique_groups(self):
        for name in ("ci.yml", "ci-ios.yml", "codeql-swift-shadow.yml"):
            with self.subTest(workflow=name):
                concurrency = load_workflow(WORKFLOWS / name)["concurrency"]
                self.assertEqual(concurrency["cancel-in-progress"],
                                 "${{ github.event_name == 'pull_request' }}")
                self.assertEqual(concurrency["group"],
                                 "${{ github.workflow }}-${{ github.ref }}-"
                                 "${{ github.event_name == 'pull_request' && 'pr' || github.run_id }}")
