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


class WatchdogTests(unittest.TestCase):
    def test_only_stale_red_or_draft_is_reported(self):
        self.assertTrue(watchdog.stalled(pull(), "red", ago(3), NOW))
        self.assertTrue(watchdog.stalled(pull(draft=True), "unknown", None, NOW))
        self.assertFalse(watchdog.stalled(pull(), "green", None, NOW))
        self.assertFalse(watchdog.stalled(pull(), "unknown", None, NOW))
        self.assertFalse(watchdog.stalled(pull(), "red", ago(1), NOW))
        self.assertFalse(watchdog.stalled(pull(updated_at=ago(1)), "red", ago(3), NOW))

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
            watchdog.process_branches(repo)
            run.assert_not_called()

    def test_old_ahead_branch_is_reported_without_creating_a_pr(self):
        repo = "kivarsha/changelog"
        branch = {"name": "work", "commit": {"sha": SHA}}
        with patch.object(watchdog, "api", side_effect=[[], [branch], {"ahead_by": 1}, branch]), \
             patch.object(watchdog, "run") as run:
            found = watchdog.process_branches(repo)
            self.assertEqual(found["branch:work"]["fingerprint"], SHA)
            run.assert_not_called()

    def test_green_pr_dispatches_existing_merge_controller(self):
        repo = "kivarsha/changelog"
        with patch.object(watchdog, "api", side_effect=[[pull()], pull()]), \
             patch.object(watchdog, "check_state", return_value=("green", None)), \
             patch.object(watchdog, "run") as run, patch.object(watchdog, "metric") as metric:
            watchdog.process_pulls(repo, {"kivarsha"}, NOW)
            run.assert_called_once_with("workflow", "run", "factory-auto-merge.yml", "--repo", repo, "--ref", "main")
            metric.assert_called_once_with("merge_reconcile_requested")

    def test_behind_update_uses_expected_head_even_if_github_rejects_it(self):
        repo = "kivarsha/changelog"
        live = pull(mergeable=True, mergeable_state="behind")
        for error in (None, RuntimeError("head changed")):
            with self.subTest(error=error), patch.object(watchdog, "api", side_effect=[[pull()], live]) as api, \
                 patch.object(watchdog, "run", side_effect=error) as run, patch.object(watchdog, "metric") as metric:
                if error:
                    with self.assertRaises(RuntimeError):
                        watchdog.process_pulls(repo, {"kivarsha"}, NOW)
                else:
                    self.assertEqual(watchdog.process_pulls(repo, {"kivarsha"}, NOW), {})
                self.assertEqual(api.call_args.args, (f"repos/{repo}/pulls/7",))
                run.assert_called_once_with("api", "--method", "PUT", f"repos/{repo}/pulls/7/update-branch",
                                            "-f", f"expected_head_sha={SHA}")
                metric.assert_called_once_with("branch_update_attempted", 7)

    def test_update_skips_unverified_live_state(self):
        repo = "kivarsha/changelog"
        behind = pull(mergeable=True, mergeable_state="behind")
        for changes in (
            {"mergeable": None}, {"mergeable": False}, {"mergeable_state": "dirty"}, {"mergeable_state": "clean"},
            {"labels": [{"name": "factory:halt"}]}, {"labels": [{"name": "factory:parked"}]},
            {"user": {"id": 2, "login": "other"}}, {"state": "closed"}, {"base": {"ref": "other"}},
            {"head": behind["head"] | {"sha": "b" * 40}},
            {"head": behind["head"] | {"repo": {"full_name": "other/changelog"}}},
        ):
            with self.subTest(changes=changes), patch.object(watchdog, "api", side_effect=[[behind], behind | changes]), \
                 patch.object(watchdog, "check_state", return_value=("unknown", None)), \
                 patch.object(watchdog, "run") as run, patch.object(watchdog, "metric") as metric:
                self.assertEqual(watchdog.process_pulls(repo, {"kivarsha"}, NOW), {})
                run.assert_not_called()
                metric.assert_not_called()

    def test_halt_prevents_all_actions(self):
        repo = "kivarsha/changelog"
        with patch.object(watchdog, "api", side_effect=[[pull(labels=[{"name": "factory:halt"}])]]), \
             patch.object(watchdog, "check_state") as check, patch.object(watchdog, "write") as write, \
             patch.object(watchdog, "run") as run:
            watchdog.process_pulls(repo, {"kivarsha"}, NOW)
            check.assert_not_called()
            write.assert_not_called()
            run.assert_not_called()

    def test_stale_head_prevents_reporting(self):
        repo = "kivarsha/changelog"
        current = pull(head={"sha": "b" * 40, "ref": "feature", "repo": {"full_name": repo}})
        with patch.object(watchdog, "api", side_effect=[[pull()], current]), \
             patch.object(watchdog, "check_state", return_value=("red", ago(3))), \
             patch.object(watchdog, "write") as write:
            self.assertEqual(watchdog.process_pulls(repo, {"kivarsha"}, NOW), {})
            write.assert_not_called()

    def test_stale_pr_is_reported_without_a_copilot_request(self):
        repo = "kivarsha/changelog"
        with patch.object(watchdog, "api", side_effect=[[pull()], pull(), pull()]), \
             patch.object(watchdog, "check_state", return_value=("red", ago(3))), \
             patch.object(watchdog, "write") as write, patch.object(watchdog, "metric") as metric:
            self.assertIn("pr:7", watchdog.process_pulls(repo, {"kivarsha"}, NOW))
            write.assert_not_called()
            metric.assert_not_called()

    def test_report_creates_labeled_issue_without_ping(self):
        repo = "kivarsha/changelog"
        found = {"branch:work": {"fingerprint": SHA, "text": "- Branch: `work`"}}
        with patch.object(watchdog, "api", side_effect=[[], [{"name": "factory:stalled"}]]), \
             patch.object(watchdog, "write") as write, \
             patch.object(watchdog, "run", return_value='{"number":42}') as run, \
             patch.object(watchdog, "metric") as metric:
            watchdog.process_report(repo, found, NOW)
            self.assertIn("labels[]=factory:stalled", run.call_args.args)
            self.assertIn("No stalled work.", run.call_args.args[-3])
            write.assert_not_called()
            metric.assert_called_once_with("report_created", 42)

    def test_branch_requires_30_minutes_observed_without_progress(self):
        repo = "kivarsha/changelog"
        found = {"branch:work": {"fingerprint": SHA, "text": "- Branch: `work`"}}
        state = {"branch:work": {"fingerprint": SHA, "since": (NOW - timedelta(minutes=31)).isoformat()}}
        body = (watchdog.REPORT_MARKER + "\n" + watchdog.STATE_MARKER +
                json.dumps(state, sort_keys=True) + " -->\n\nNo stalled work.")
        report = {"number": 42, "user": {"id": watchdog.BOT_ID}, "body": body,
                  "labels": [{"name": "factory:stalled"}]}
        with patch.object(watchdog, "api", return_value=[report]), \
             patch.object(watchdog, "run") as run, patch.object(watchdog, "metric"):
            watchdog.process_report(repo, found, NOW)
            self.assertIn("- Branch: `work`", run.call_args.args[-1])
        found["branch:work"]["fingerprint"] = "b" * 40
        with patch.object(watchdog, "api", return_value=[report]), \
             patch.object(watchdog, "run") as run, patch.object(watchdog, "metric"):
            watchdog.process_report(repo, found, NOW)
            self.assertIn("No stalled work.", run.call_args.args[-1])

    def test_report_waits_two_hours_and_limits_owner_ping(self):
        repo = "kivarsha/changelog"
        found = {"pr:7": {"fingerprint": SHA, "text": "- #7: red checks"}}
        state = {"pr:7": {"fingerprint": SHA, "since": ago(3)}}
        body = (watchdog.REPORT_MARKER + "\n" + watchdog.STATE_MARKER +
                json.dumps(state, sort_keys=True) + " -->\n\n- #7: red checks")
        report = {"number": 42, "user": {"id": watchdog.BOT_ID}, "body": body,
                  "labels": [{"name": "factory:stalled"}]}
        with patch.object(watchdog, "api", side_effect=[[report], []]), \
             patch.object(watchdog, "write") as write, patch.object(watchdog, "metric") as metric:
            watchdog.process_report(repo, found, NOW)
            self.assertIn(watchdog.OWNER_MARKER, write.call_args.args[-1])
            metric.assert_called_once_with("owner_notified", 42)
        recent = [{"user": {"id": watchdog.BOT_ID}, "body": watchdog.OWNER_MARKER, "created_at": ago(1)}]
        with patch.object(watchdog, "api", side_effect=[[report], recent]), \
             patch.object(watchdog, "write") as write:
            watchdog.process_report(repo, found, NOW)
            write.assert_not_called()
        found["pr:7"]["fingerprint"] = "b" * 40
        with patch.object(watchdog, "api", return_value=[report]), \
             patch.object(watchdog, "write") as write, patch.object(watchdog, "run") as run, \
             patch.object(watchdog, "metric"):
            watchdog.process_report(repo, found, NOW)
            self.assertIn(NOW.isoformat(), run.call_args.args[-1])
            write.assert_not_called()

    def test_report_clears_resolved_work_and_rejects_duplicate_reports(self):
        repo = "kivarsha/changelog"
        state = {"branch:work": {"fingerprint": SHA, "since": ago(3)}}
        body = (watchdog.REPORT_MARKER + "\n" + watchdog.STATE_MARKER +
                json.dumps(state, sort_keys=True) + " -->\n\n- Branch: `work`")
        report = {"number": 42, "user": {"id": watchdog.BOT_ID}, "body": body,
                  "labels": [{"name": "factory:stalled"}]}
        with patch.object(watchdog, "api", return_value=[report]), \
             patch.object(watchdog, "run") as run, patch.object(watchdog, "write") as write, \
             patch.object(watchdog, "metric"):
            watchdog.process_report(repo, {}, NOW)
            self.assertIn("No stalled work.", run.call_args.args[-1])
            write.assert_not_called()
        with patch.object(watchdog, "api", return_value=[report, report]):
            with self.assertRaises(ValueError):
                watchdog.process_report(repo, {}, NOW)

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
             patch.object(watchdog, "process_pulls", return_value={}) as pulls, \
             patch.object(watchdog, "process_issues") as issues, \
             patch.object(watchdog, "process_report") as report:
            with self.assertRaises(RuntimeError):
                watchdog.main()
            pulls.assert_called_once()
            issues.assert_called_once()
            report.assert_not_called()

    def test_probe_only_comments_on_marked_halted_owner_draft(self):
        repo = "kivarsha/changelog"
        target = pull(draft=True, body=watchdog.PROBE_MARKER,
                      labels=[{"name": "factory:halt"}])
        with patch.dict(os.environ, {"GITHUB_ACTOR": "kivarsha"}), \
             patch.object(watchdog, "api", side_effect=[target, []]), \
             patch.object(watchdog, "write") as write, patch.object(watchdog, "metric") as metric:
            watchdog.probe_copilot(repo, "7")
            self.assertIn("@copilot", write.call_args.args[-1])
            metric.assert_called_once_with("copilot_probe", 7)
        with patch.dict(os.environ, {"GITHUB_ACTOR": "kivarsha"}), \
             patch.object(watchdog, "api", return_value=target | {"labels": []}), \
             patch.object(watchdog, "write") as write:
            with self.assertRaises(ValueError):
                watchdog.probe_copilot(repo, "7")
            write.assert_not_called()
        with patch.dict(os.environ, {"GITHUB_ACTOR": "other"}), \
             patch.object(watchdog, "api") as api:
            with self.assertRaises(ValueError):
                watchdog.probe_copilot(repo, "7")
            api.assert_not_called()

    def test_probe_is_idempotent(self):
        target = pull(draft=True, body=watchdog.PROBE_MARKER,
                      labels=[{"name": "factory:halt"}])
        comment = {"user": {"id": watchdog.BOT_ID}, "body": watchdog.PROBE_MARKER}
        with patch.dict(os.environ, {"GITHUB_ACTOR": "kivarsha"}), \
             patch.object(watchdog, "api", side_effect=[target, [comment]]), \
             patch.object(watchdog, "write") as write:
            watchdog.probe_copilot("kivarsha/changelog", "7")
            write.assert_not_called()
