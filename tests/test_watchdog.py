from datetime import datetime, timedelta, timezone
import json
import os
import subprocess
import unittest
from unittest.mock import patch

from scripts.factory import watchdog


NOW = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)
SHA = "a" * 40


def ago(hours):
    return (NOW - timedelta(hours=hours)).isoformat()


def pull(**overrides):
    return {
        "number": 7, "state": "open", "draft": False, "updated_at": ago(5),
        "base": {"ref": "main"}, "head": {"sha": SHA, "ref": "feature",
                                         "repo": {"full_name": "kivarsha/changelog"}},
        "labels": [], "auto_merge": None, "user": {"id": 1, "login": "kivarsha"},
    } | overrides


def mention(hours=3, sha=SHA, user=watchdog.BOT_ID):
    return {"user": {"id": user}, "created_at": ago(hours),
            "body": watchdog.MENTION + sha + " -->"}


class WatchdogTests(unittest.TestCase):
    def test_only_stale_red_or_draft_gets_a_copilot_request(self):
        self.assertEqual(watchdog.plan_action(pull(), "red", ago(3), [], NOW), "copilot")
        self.assertEqual(watchdog.plan_action(pull(draft=True), "unknown", None, [], NOW), "copilot")
        self.assertIsNone(watchdog.plan_action(pull(), "green", None, [], NOW))
        self.assertIsNone(watchdog.plan_action(pull(), "unknown", None, [], NOW))
        self.assertIsNone(watchdog.plan_action(pull(), "red", ago(1), [], NOW))
        self.assertIsNone(watchdog.plan_action(pull(updated_at=ago(1)), "red", ago(3), [], NOW))

    def test_second_stage_requires_two_hours_and_same_head(self):
        self.assertIsNone(watchdog.plan_action(pull(), "red", ago(5), [mention(1)], NOW))
        self.assertEqual(watchdog.plan_action(pull(), "red", ago(5), [mention(3)], NOW), "owner")
        self.assertEqual(watchdog.plan_action(pull(), "red", ago(5), [mention(3, "b" * 40)], NOW),
                         "copilot")
        self.assertEqual(watchdog.plan_action(pull(), "red", ago(5), [mention(3, user=123)], NOW),
                         "copilot")
        self.assertIsNone(watchdog.plan_action(pull(updated_at=ago(1)), "red", ago(5), [mention(3)], NOW))

    def test_owner_limit_is_repository_wide_and_rolling(self):
        ping = {"user": {"id": watchdog.BOT_ID}, "body": watchdog.OWNER_MARKER, "created_at": ago(23)}
        self.assertTrue(watchdog.owner_ping_recent([ping], NOW))
        self.assertFalse(watchdog.owner_ping_recent([ping | {"created_at": ago(25)}], NOW))
        self.assertFalse(watchdog.owner_ping_recent([ping | {"user": {"id": 123}}], NOW))

    def test_checks_fail_closed_and_track_failure_age(self):
        checks = [{"name": "ci-core", "state": "FAILURE", "completedAt": ago(3)},
                  {"name": "ci-ios", "state": "SUCCESS", "completedAt": ago(4)}]
        result = subprocess.CompletedProcess([], 1, json.dumps(checks), "")
        with patch.object(watchdog.subprocess, "run", return_value=result), \
             patch.dict(os.environ, {"GH_REPO": "kivarsha/changelog"}):
            self.assertEqual(watchdog.check_state(7), ("red", ago(3)))
            result.stdout = json.dumps(checks[:1])
            self.assertEqual(watchdog.check_state(7), ("unknown", None))
            result.stdout = json.dumps([checks[0] | {"state": "SUCCESS"}, checks[1]])
            self.assertEqual(watchdog.check_state(7), ("green", None))
            result.returncode = 2
            with self.assertRaises(RuntimeError):
                watchdog.check_state(7)

    def test_trust_and_branch_limits(self):
        self.assertTrue(watchdog.trusted_pull(pull(), "kivarsha/changelog", {"kivarsha"}))
        self.assertFalse(watchdog.trusted_pull(pull(user={"id": 2, "login": "other"}),
                                               "kivarsha/changelog", {"kivarsha"}))
        self.assertFalse(watchdog.trusted_pull(pull(head={"sha": SHA, "ref": "x", "repo": None}),
                                               "kivarsha/changelog", {"kivarsha"}))
        for name in ("main", "factory-assets", "work`@owner", "-invalid"):
            self.assertFalse(watchdog.safe_branch(name))
        self.assertTrue(watchdog.safe_branch("copilot/fix-ci"))

    def test_existing_closed_pr_does_not_create_duplicate(self):
        repo = "kivarsha/changelog"
        branch = {"name": "old", "commit": {"sha": SHA}}
        closed = pull(state="closed", head={"sha": SHA, "ref": "old", "repo": {"full_name": repo}})
        with patch.object(watchdog, "api", side_effect=[[closed], [branch]]), \
             patch.object(watchdog, "run") as run:
            watchdog.process_branches(repo, NOW)
            run.assert_not_called()

    def test_old_ahead_branch_creates_draft_with_trusted_provenance(self):
        repo = "kivarsha/changelog"
        branch = {"name": "work", "commit": {"sha": SHA}}
        commit = {"commit": {"committer": {"date": ago(1)}}}
        with patch.object(watchdog, "api", side_effect=[[], [branch], commit, {"ahead_by": 1}, branch]), \
             patch.object(watchdog, "run", return_value=f"https://github.com/{repo}/pull/42\n") as run, \
             patch.object(watchdog, "metric") as metric, patch.dict(os.environ, {"GITHUB_RUN_ID": "99"}):
            watchdog.process_branches(repo, NOW)
            self.assertIn("--draft", run.call_args.args)
            self.assertIn("Branch: `work`\n\n<!-- factory-watchdog:branch:v1:99 -->", run.call_args.args)
            metric.assert_called_once_with("draft_created", 42)

    def test_green_pr_dispatches_existing_merge_controller(self):
        repo = "kivarsha/changelog"
        with patch.object(watchdog, "api", side_effect=[[pull()], [], []]), \
             patch.object(watchdog, "check_state", return_value=("green", None)), \
             patch.object(watchdog, "run") as run, patch.object(watchdog, "metric") as metric:
            watchdog.process_pulls(repo, {"kivarsha"}, NOW)
            run.assert_called_once_with("workflow", "run", "factory-auto-merge.yml", "--repo", repo, "--ref", "main")
            metric.assert_called_once_with("merge_reconcile_requested")

    def test_halt_prevents_all_actions(self):
        repo = "kivarsha/changelog"
        with patch.object(watchdog, "api", side_effect=[[pull(labels=[{"name": "factory:halt"}])], []]), \
             patch.object(watchdog, "check_state") as check, patch.object(watchdog, "write") as write, \
             patch.object(watchdog, "run") as run:
            watchdog.process_pulls(repo, {"kivarsha"}, NOW)
            check.assert_not_called()
            write.assert_not_called()
            run.assert_not_called()

    def test_stale_head_prevents_comments(self):
        repo = "kivarsha/changelog"
        current = pull(head={"sha": "b" * 40, "ref": "feature", "repo": {"full_name": repo}})
        with patch.object(watchdog, "api", side_effect=[[pull()], [], [], current]), \
             patch.object(watchdog, "check_state", return_value=("red", ago(3))), \
             patch.object(watchdog, "write") as write:
            watchdog.process_pulls(repo, {"kivarsha"}, NOW)
            write.assert_not_called()

    def test_stale_pr_receives_one_bound_copilot_request(self):
        repo = "kivarsha/changelog"
        with patch.object(watchdog, "api", side_effect=[[pull()], [], [], pull()]), \
             patch.object(watchdog, "check_state", return_value=("red", ago(3))), \
             patch.object(watchdog, "write") as write, patch.object(watchdog, "metric") as metric:
            watchdog.process_pulls(repo, {"kivarsha"}, NOW)
            self.assertIn(watchdog.MENTION + SHA, write.call_args.args[-1])
            metric.assert_called_once_with("copilot_requested", 7)

    def test_owner_ping_rate_limit_does_not_prevent_stalled_label(self):
        repo = "kivarsha/changelog"
        recent = [{"user": {"id": watchdog.BOT_ID}, "body": watchdog.OWNER_MARKER, "created_at": ago(1)}]
        with patch.object(watchdog, "api", side_effect=[[pull()], recent, [mention()], pull()]), \
             patch.object(watchdog, "check_state", return_value=("red", ago(5))), \
             patch.object(watchdog, "write") as write, patch.object(watchdog, "run"), \
             patch.object(watchdog, "metric") as metric:
            watchdog.process_pulls(repo, {"kivarsha"}, NOW)
            self.assertEqual(write.call_count, 1)
            self.assertIn("labels[]=factory:stalled", write.call_args.args)
            metric.assert_called_once_with("stalled_labeled", 7)

    def test_assignment_dispatch_only_after_switch_and_plan_age(self):
        repo = "kivarsha/changelog"
        issue = {"number": 4, "labels": [{"name": "plan:posted"}], "assignees": []}
        with patch.object(watchdog, "api", side_effect=[[issue], []]), \
             patch.object(watchdog, "label_since", return_value=ago(2)), \
             patch.object(watchdog, "run") as run, patch.object(watchdog, "metric"):
            watchdog.process_issues(repo, NOW, True)
            run.assert_called_once_with("workflow", "run", "factory-assign.yml", "--repo", repo, "--ref", "main")
        with patch.object(watchdog, "api", return_value=[]), patch.object(watchdog, "run") as run:
            watchdog.process_issues(repo, NOW, False)
            run.assert_not_called()

    def test_branch_failure_does_not_block_other_controllers(self):
        with patch.dict(os.environ, {"GH_REPO": "kivarsha/changelog", "FACTORY_ALLOWED_AUTHORS": '["kivarsha"]'}), \
             patch.object(watchdog, "process_branches", side_effect=RuntimeError), \
             patch.object(watchdog, "process_pulls") as pulls, patch.object(watchdog, "process_issues") as issues:
            with self.assertRaises(RuntimeError):
                watchdog.main()
            pulls.assert_called_once()
            issues.assert_called_once()
