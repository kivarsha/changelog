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

    def test_only_pr_runs_cancel_and_other_runs_have_unique_groups(self):
        for name in ("ci.yml", "ci-ios.yml", "codeql-swift-shadow.yml"):
            with self.subTest(workflow=name):
                concurrency = load_workflow(WORKFLOWS / name)["concurrency"]
                self.assertEqual(concurrency["cancel-in-progress"],
                                 "${{ github.event_name == 'pull_request' }}")
                self.assertEqual(concurrency["group"],
                                 "${{ github.workflow }}-${{ github.ref }}-"
                                 "${{ github.event_name == 'pull_request' && 'pr' || github.run_id }}")
