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

    def test_decisions_poll_every_five_minutes(self):
        workflow = Path(__file__).resolve().parents[1] / ".github/workflows/factory-decisions.yml"
        result = subprocess.run(
            ["ruby", "-ryaml", "-rjson", "-e",
             'puts JSON.generate(YAML.safe_load(File.read(ARGV[0]))[true])', str(workflow)],
            check=True, stdout=subprocess.PIPE, text=True,
        )
        triggers = json.loads(result.stdout)
        self.assertIn({"cron": "*/5 * * * *"}, triggers["schedule"])
        self.assertIn("created", triggers["issue_comment"]["types"])
        self.assertIn("workflow_dispatch", triggers)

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
        with self.assertRaises(ValueError):
            state([self.comments[0] | {"id": 43}, self.comments[1]])

    def test_bad_issue_does_not_block_other_reminders(self):
        issues = [{"number": number, "user": {"login": "kivarsha"}} for number in (1, 2)]
        with patch.object(decisions, "api", return_value=issues), \
             patch.object(decisions, "comments", side_effect=[[], self.comments]), \
             patch.object(decisions.subprocess, "run") as post, \
             patch.dict(os.environ, {"GH_REPO": "kivarsha/changelog", "FACTORY_ALLOWED_AUTHORS": '["kivarsha"]'}), \
             patch.object(sys, "argv", ["decisions.py", "remind"]):
            with self.assertRaises(ValueError):
                decisions.main()
            self.assertEqual(post.call_args.args[0][:4], ["gh", "issue", "comment", "2"])

    def test_conflict_gets_one_reminder_with_resolution(self):
        issues = [{"number": 2, "user": {"login": "kivarsha"}}]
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

    def test_reaction_is_acknowledged_and_dispatches_assignment(self):
        self.comments[1]["id"] = 44
        self.comments[1]["body"] += "\nReact to answer. Comment if you need more."
        reaction = {"id": 101, "user": {"login": "kivarsha"}, "content": "tada",
                    "created_at": "2026-01-03T00:00:00Z"}
        issue = {"number": 2, "user": {"login": "kivarsha"}, "assignees": []}
        with patch.object(decisions, "api", side_effect=[[issue], [reaction]]), \
             patch.object(decisions, "comments", return_value=self.comments), \
             patch.object(decisions.subprocess, "run") as calls, \
             patch.dict(os.environ, {"GH_REPO": "kivarsha/changelog",
                                     "FACTORY_ALLOWED_AUTHORS": '["kivarsha"]',
                                     "FACTORY_ASSIGN_ENABLED": "true"}), \
             patch.object(sys, "argv", ["decisions.py", "reconcile"]):
            decisions.main()
            self.assertIn("Got it: B (🎉)", calls.call_args_list[0].args[0][-1])
            self.assertIn("factory-reaction-ack:v1:42:101", calls.call_args_list[0].args[0][-1])
            self.assertEqual(calls.call_args_list[1].args[0][1:4], ["workflow", "run", "factory-assign.yml"])

    def test_hold_is_acknowledged_without_assignment(self):
        self.comments[1]["id"] = 44
        self.comments[1]["body"] += "\nReact to answer. Comment if you need more."
        reaction = {"id": 101, "user": {"login": "kivarsha"}, "content": "-1",
                    "created_at": "2026-01-03T00:00:00Z"}
        issue = {"number": 2, "user": {"login": "kivarsha"}, "assignees": []}
        with patch.object(decisions, "api", side_effect=[[issue], [reaction]]), \
             patch.object(decisions, "comments", return_value=self.comments), \
             patch.object(decisions.subprocess, "run") as calls, \
             patch.dict(os.environ, {"GH_REPO": "kivarsha/changelog",
                                     "FACTORY_ALLOWED_AUTHORS": '["kivarsha"]',
                                     "FACTORY_ASSIGN_ENABLED": "true"}), \
             patch.object(sys, "argv", ["decisions.py", "reconcile"]):
            decisions.main()
            self.assertEqual(calls.call_count, 1)
            self.assertIn("Assignment is paused.", calls.call_args.args[0][-1])

    def test_existing_copilot_assignee_does_not_dispatch_again(self):
        self.comments[1]["id"] = 44
        self.comments[1]["body"] += "\nReact to answer. Comment if you need more."
        reaction = {"id": 101, "user": {"login": "kivarsha"}, "content": "+1",
                    "created_at": "2026-01-03T00:00:00Z"}
        issue = {"number": 2, "user": {"login": "kivarsha"},
                 "assignees": [{"id": 198982749, "login": "Copilot"}]}
        with patch.object(decisions, "api", side_effect=[[issue], [reaction]]), \
             patch.object(decisions, "comments", return_value=self.comments), \
             patch.object(decisions.subprocess, "run") as calls, \
             patch.dict(os.environ, {"GH_REPO": "kivarsha/changelog",
                                     "FACTORY_ALLOWED_AUTHORS": '["kivarsha"]',
                                     "FACTORY_ASSIGN_ENABLED": "true"}), \
             patch.object(sys, "argv", ["decisions.py", "reconcile"]):
            decisions.main()
            self.assertEqual(calls.call_count, 1)

    def test_newer_command_supersedes_reaction_and_equal_time_is_ambiguous(self):
        self.comments[1]["id"] = 44
        self.comments[1]["body"] += "\nReact to answer. Comment if you need more."
        reaction = {"id": 101, "user": {"login": "kivarsha"}, "content": "-1",
                    "created_at": "2026-01-03T00:00:00Z"}
        command = {"user": {"login": "kivarsha"}, "body": "/decide A",
                   "created_at": "2026-01-04T00:00:00Z", "updated_at": "2026-01-04T00:00:00Z"}
        when = datetime(2026, 1, 2, tzinfo=timezone.utc)
        with patch.object(decisions, "api", return_value=[reaction]):
            self.assertIsNone(decisions.reaction_choice("kivarsha/changelog", self.comments + [command], 42, when, 2))
            command["created_at"] = command["updated_at"] = reaction["created_at"]
            self.assertEqual(decisions.reaction_choice("kivarsha/changelog", self.comments + [command], 42, when, 2)[0],
                             "ambiguous")

    def test_ack_is_idempotent_and_ambiguous_choice_asks_once(self):
        choice = ("B", 101, "tada")
        previous = {"user": {"id": 41898282},
                    "body": "<!-- factory-reaction-ack:v1:42:101 -->"}
        with patch.object(decisions.subprocess, "run") as calls:
            decisions.acknowledge_reaction(2, [previous], 42, choice, True)
            calls.assert_not_called()
            decisions.acknowledge_reaction(2, [], 42, ("ambiguous", None, None), True)
            self.assertIn("@kivarsha", calls.call_args.args[0][-1])
            self.assertIn("remove all but your choice", calls.call_args.args[0][-1])
            marker = {"user": {"id": 41898282},
                      "body": "<!-- factory-reaction-ack:v1:42:ambiguous -->"}
            decisions.acknowledge_reaction(2, [marker], 42, ("ambiguous", None, None), True)
            self.assertEqual(calls.call_count, 1)

    def test_hold_does_not_claim_to_pause_an_assigned_agent(self):
        with patch.object(decisions.subprocess, "run") as calls:
            decisions.acknowledge_reaction(2, [], 42, ("hold", 101, "-1"), True, assigned=True)
            self.assertIn("already assigned", calls.call_args.args[0][-1])
            self.assertNotIn("paused", calls.call_args.args[0][-1])


if __name__ == "__main__":
    unittest.main()
