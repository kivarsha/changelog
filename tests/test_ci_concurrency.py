import unittest

from tests.test_assignment_isolation import WORKFLOWS, load_workflow


class CIConcurrencyTests(unittest.TestCase):
    def test_only_pr_runs_cancel_and_other_runs_have_unique_groups(self):
        for name in ("ci.yml", "ci-ios.yml", "codeql-swift-shadow.yml"):
            with self.subTest(workflow=name):
                concurrency = load_workflow(WORKFLOWS / name)["concurrency"]
                self.assertEqual(concurrency["cancel-in-progress"],
                                 "${{ github.event_name == 'pull_request' }}")
                self.assertEqual(concurrency["group"],
                                 "${{ github.workflow }}-${{ github.ref }}-"
                                 "${{ github.event_name == 'pull_request' && 'pr' || github.run_id }}")
