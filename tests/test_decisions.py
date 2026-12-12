import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from scripts.factory import decisions
from scripts.factory.decisions import state, valid_reply
from tests.test_planner import example


class DecisionTests(unittest.TestCase):
    def test_reminder_triggers_share_a_concurrency_group(self):
        workflow = Path(__file__).resolve().parents[1] / ".github/workflows/factory-decisions.yml"
        result = subprocess.run(
            ["ruby", "-ryaml", "-rjson", "-e",
             'puts JSON.generate(YAML.safe_load(File.read(ARGV[0]))["concurrency"])', str(workflow)],
            check=True, stdout=subprocess.PIPE, text=True,
        )
        concurrency = json.loads(result.stdout)
        self.assertTrue(concurrency["group"])
        self.assertIs(concurrency["cancel-in-progress"], False)

    def setUp(self):
        data = example()
        data.update(decision_needed=True, question="Which option?", options=["One", "Two"], recommendation="One")
        plan = (
            "Factory plan (v1)\n"
            "- [ ] Architecture/simplicity: review\n"
            "- [ ] Design/accessibility: review\n"
            "- [ ] Security/privacy: review\n"
            "- [ ] Test: review\n"
            "```json\n" + json.dumps(data) + "\n```"
        )
        self.comments = [
            {"id": 42, "user": {"id": 41898282}, "body": plan,
             "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"},
            {"user": {"id": 41898282}, "body": "Which option? @kivarsha\n<!-- factory-decision:v2:42 -->",
             "created_at": "2026-01-02T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z"},
        ]

    def test_owner_reply_must_be_current_and_match_an_option(self):
        when = datetime(2026, 1, 2, tzinfo=timezone.utc)
        reply = {"user": {"login": "kivarsha"}, "body": "/decide B",
                 "created_at": "2026-01-03T00:00:00Z", "updated_at": "2026-01-03T00:00:00Z"}
        self.assertTrue(valid_reply(reply, when, 2))
        self.assertFalse(valid_reply(reply | {"body": "/decide C"}, when, 2))
        self.assertFalse(valid_reply(reply | {"user": {"login": "other"}}, when, 2))
        self.assertFalse(valid_reply(reply | {"updated_at": "2026-01-04T00:00:00Z"}, when, 2))
        self.assertTrue(valid_reply(reply | {"body": "/approve"}, when, 2))

    def test_state_identifies_replies_and_one_reminder(self):
        _, _, answered, reminded, _, _ = state(self.comments)
        self.assertFalse(answered)
        self.assertFalse(reminded)
        reminder = {"user": {"id": 41898282}, "body": "<!-- factory-decision-reminder:v2:42 -->"}
        self.assertTrue(state(self.comments + [reminder])[3])
        with self.assertRaises(ValueError):
            state(self.comments + [self.comments[1]])
        reply = {"user": {"login": "kivarsha"}, "body": "/decide A",
                 "created_at": "2026-01-03T00:00:00Z", "updated_at": "2026-01-03T00:00:00Z"}
        self.assertTrue(state(self.comments + [reply])[2])
        self.assertFalse(state(self.comments + [reply, reply | {"body": "/decide B"}])[2])
        self.assertTrue(state(self.comments + [reply, reply | {"body": "/decide B"}])[4])
        rejected = reply | {"body": "/reject"}
        self.assertTrue(state(self.comments + [rejected])[2])
        self.assertTrue(state(self.comments + [reply, rejected])[4])
        self.assertFalse(state(self.comments + [rejected | {"user": {"login": "other"}}])[2])
        with self.assertRaises(ValueError):
            state([self.comments[0] | {"id": 43}, self.comments[1]])

    def test_bad_issue_does_not_block_other_reminders(self):
        issues = [{"number": number, "user": {"login": "kivarsha"},
                   "labels": [{"name": "needs:decision"}]} for number in (1, 2)]
        with patch.object(decisions, "api", return_value=issues), \
             patch.object(decisions, "comments", side_effect=[[], self.comments]), \
             patch.object(decisions.subprocess, "run") as post, \
             patch.dict(os.environ, {"GH_REPO": "kivarsha/changelog", "FACTORY_ALLOWED_AUTHORS": '["kivarsha"]'}), \
             patch.object(sys, "argv", ["decisions.py", "remind"]):
            with self.assertRaises(ValueError):
                decisions.main()
            self.assertEqual(post.call_args.args[0][:4], ["gh", "issue", "comment", "2"])

    def test_conflict_gets_one_reminder_with_resolution(self):
        issues = [{"number": 2, "user": {"login": "kivarsha"}, "labels": [{"name": "needs:decision"}]}]
        reply = {"user": {"login": "kivarsha"}, "body": "/decide A",
                 "created_at": "2026-01-03T00:00:00Z", "updated_at": "2026-01-03T00:00:00Z"}
        with patch.object(decisions, "api", return_value=issues), \
             patch.object(decisions, "comments", return_value=self.comments + [reply, reply | {"body": "/decide B"}]), \
             patch.object(decisions.subprocess, "run") as post, \
             patch.object(decisions, "metric") as metric, \
             patch.dict(os.environ, {"GH_REPO": "kivarsha/changelog", "FACTORY_ALLOWED_AUTHORS": '["kivarsha"]'}), \
             patch.object(sys, "argv", ["decisions.py", "remind"]):
            decisions.main()
            self.assertIn("Conflicting replies", post.call_args.args[0][-1])
            metric.assert_called_once_with("decision_reminded", 2)

    def test_decision_labels_and_parked_follow_live_answer(self):
        reply = {"user": {"login": "kivarsha"}, "body": "/decide A",
                 "created_at": "2026-01-03T00:00:00Z", "updated_at": "2026-01-03T00:00:00Z"}
        reminder = {"user": {"id": 41898282}, "body": "<!-- factory-decision-reminder:v2:42 -->"}
        repo = "kivarsha/changelog"
        path = f"repos/{repo}/issues/2/labels"
        mark = ["gh", "api", "--method", "POST", path, "-f", "labels[]=decision:made"]
        reopen = ["gh", "api", "--method", "POST", path, "-f", "labels[]=needs:decision"]
        remove = ["gh", "api", "--method", "DELETE"]
        no_longer_needed = remove + [path + "/needs%3Adecision"]
        no_longer_made = remove + [path + "/decision%3Amade"]
        unpark = remove + [path + "/factory%3Aparked"]
        # None means the parking record must not even be consulted.
        cases = [
            ("matched", ["needs:decision", "factory:parked"], [reply], True, [mark, no_longer_needed, unpark]),
            ("unmatched", ["needs:decision", "factory:parked"], [reply], False, [mark, no_longer_needed]),
            ("rejected", ["decision:made", "factory:parked"], [reply | {"body": "/reject"}], True, [unpark]),
            ("invalid choice", ["decision:made", "factory:parked"], [reply | {"body": "/decide C"}], None,
             [reopen, no_longer_made]),
            ("deleted answer", ["decision:made"], [], None, [reopen, no_longer_made]),
            ("conflict", ["decision:made", "factory:parked"], [reply, reply | {"body": "/reject"}], None,
             [reopen, no_longer_made]),
            ("halt wins", ["factory:halt", "needs:decision", "factory:parked"], [reply], None, []),
        ]
        for case, labels, replies, matched, expected in cases:
            issue = {"number": 2, "user": {"login": "kivarsha"}, "labels": [{"name": name} for name in labels]}
            issue_comments = self.comments + [reminder] + replies
            repo_labels = [{"name": "needs:decision"}, {"name": "decision:made"}]
            with self.subTest(case=case), patch.object(decisions, "api", side_effect=[[issue], repo_labels]), \
                 patch.object(decisions, "comments", return_value=issue_comments), \
                 patch.object(decisions.parking, "decision_matches", return_value=matched) as matches, \
                 patch.object(decisions.subprocess, "run") as edit, \
                 patch.dict(os.environ, {"GH_REPO": repo, "FACTORY_ALLOWED_AUTHORS": '["kivarsha"]'}), \
                 patch.object(sys, "argv", ["decisions.py", "remind"]):
                decisions.main()
                if matched is None:
                    matches.assert_not_called()
                else:
                    matches.assert_called_once_with(repo, 2, issue_comments, 42)
                self.assertEqual([call.args[0] for call in edit.call_args_list], expected)

    def test_new_repository_creates_decision_label_before_removing_needs_decision(self):
        repo = "kivarsha/changelog"
        with patch.object(decisions, "api", return_value=[{"name": "needs:decision"}]) as catalog, \
             patch.object(decisions.subprocess, "run") as edit:
            decisions.update_labels(repo, 2, {"needs:decision"}, True, self.comments, 42)
            catalog.assert_called_once_with(f"repos/{repo}/labels?per_page=100", paginate=True)
            commands = [call.args[0] for call in edit.call_args_list]
            self.assertEqual(commands[0][:6], ["gh", "label", "create", "decision:made", "--repo", repo])
            self.assertEqual([command[3] for command in commands[1:]], ["POST", "DELETE"])


if __name__ == "__main__":
    unittest.main()
