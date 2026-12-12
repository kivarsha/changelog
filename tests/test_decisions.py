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
            {"id": 42, "user": {"id": 41898282}, "body": plan, "issue_url": "https://api.github.com/repos/kivarsha/changelog/issues/2",
             "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"},
            {"id": 44, "user": {"id": 41898282}, "issue_url": self.comments_url(2), "body":
             ("Which option? @kivarsha\n\nA. One\nB. Two\n\nRecommendation: One\n\n"
              "Reply `/decide A`, `/decide B`, `/decide C` or `/approve`.\n\n<!-- factory-decision:v2:42 -->\n"),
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
        reply = {"id": 74, "user": {"login": "kivarsha"}, "body": "/decide A",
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
        reply = {"id": 74, "user": {"login": "kivarsha"}, "body": "/decide A",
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

    repo = "kivarsha/changelog"

    def comments_url(self, number):
        return f"https://api.github.com/repos/{self.repo}/issues/{number}"

    @staticmethod
    def comment(event_id, day, body, bot=False):
        when = f"2026-01-{day:02d}T00:00:00Z"
        return {"id": event_id, "body": body, "user": {"id": 41898282} if bot else {"login": "kivarsha"},
                "created_at": when, "updated_at": when}

    def inbox_fixture(self):
        plan = decisions.parse_comment(self.comments[0]["body"])
        card = self.comment(55, 2, decisions.decision_inbox.card_body(self.repo, 5, plan, 42), bot=True)
        card["issue_url"] = f"https://api.github.com/repos/{self.repo}/issues/8"
        self.comments = self.comments[:1]
        self.comments[0]["issue_url"] = f"https://api.github.com/repos/{self.repo}/issues/5"
        return plan, card

    def poll(self, plan, card, reactions, inbox=None):
        with patch.object(decisions, "api", side_effect=[reactions, card]), patch.object(decisions, "run") as run:
            result = decisions.reconcile_card(self.repo, 5, plan, self.comments[0], self.comments, inbox or [], card, 8)
            return result, [c.args for c in run.call_args_list]

    def test_receipt_then_collapse_repeat_change_and_retract(self):
        plan, card = self.inbox_fixture()
        def reaction(event_id, day, emoji):
            return self.comment(event_id, day, "") | {"content": emoji}
        first = reaction(71, 3, "+1")
        result, calls = self.poll(plan, card, [first])
        self.assertTrue(result)
        self.assertEqual(calls[0][:3], ("issue", "comment", "5"))
        self.assertTrue(calls[0][-1].endswith("<!-- factory-answer:v1:42:55:reaction:71:A -->"))
        self.comments.append(self.comment(81, 4, calls[0][-1], bot=True))
        card.update(body=calls[1][-1].removeprefix("body="), updated_at=self.comments[-1]["created_at"])
        self.assertEqual(card["body"], "✅ Decided: A (2026-01-03)\n\n<!-- factory-decision:v2:42 -->")
        self.assertEqual(self.poll(plan, card, [first]), (True, []))
        self.assertFalse(self.poll(plan, card, [reaction(72, 4, "hooray")])[0])  # Same second as edit.
        second = reaction(73, 5, "hooray")
        result, calls = self.poll(plan, card, [first, second])
        self.assertTrue(result)
        self.assertTrue(calls[0][-1].endswith("<!-- factory-answer:v1:42:55:reaction:73:B -->"))
        self.comments.append(self.comment(82, 6, calls[0][-1], bot=True))
        card.update(body=calls[1][-1].removeprefix("body="), updated_at=self.comments[-1]["created_at"])
        result, calls = self.poll(plan, card, [first])
        self.assertFalse(result)
        self.assertIn("🚀 A.", calls[0][-1])
        card.update(body=calls[0][-1].removeprefix("body="), updated_at=self.comment(83, 7, "")["created_at"])
        self.assertEqual(self.poll(plan, card, [first]), (False, []))
        self.assertTrue(self.poll(plan, card, [first, reaction(74, 8, "rocket")])[0])

    def test_latest_input_scope_and_veto(self):
        plan, card = self.inbox_fixture()
        source = self.comment(71, 3, "/decide B")
        self.comments.append(source)
        for cmd in ("/approve", "/approve another/repo#5", "/approve kivarsha/changelog#7", "/decide A #5"):
            result, calls = self.poll(plan, card, [], [self.comment(72, 4, cmd)])
            self.assertTrue(result)
            self.assertIn(":source:71:B -->", calls[0][-1])
        good = self.comment(72, 4, "/decide kivarsha/changelog#5 A")
        self.assertIn(":inbox:72:A -->", self.poll(plan, card, [], [good])[1][0][-1])
        self.assertIn(":source:71:B -->", self.poll(plan, card, [], [good | {"updated_at": source["created_at"]}])[1][0][-1])
        self.assertIn(":source:71:B -->", self.poll(plan, card, [], [good | {"user": {"login": "other"}}])[1][0][-1])
        for choice in ("-1", "confused", "heart"):
            result, calls = self.poll(plan, card, [self.comment(73, 5, "") | {"content": choice}], [good])
            self.assertFalse(result)
            self.assertEqual(calls[0][2], "8")
        self.assertFalse(self.poll(plan, card, [self.comment(73, 4, "") | {"content": "hooray"}], [good])[0])
        self.comments.append(self.comment(74, 2, "/reject"))
        rejected, calls = self.poll(plan, card, [], [good])
        self.assertIsNone(rejected)
        ack = self.comment(90, 5, calls[0][-1], bot=True)
        self.assertIn("You rejected this plan", ack["body"])
        self.assertEqual(self.poll(plan, card, [], [good, ack]), (None, []))

    def test_scoped_malformed_command_blocks_older_approval(self):
        plan, card = self.inbox_fixture()
        self.comments.append(self.comment(80, 3, "/approve"))
        for invalid in ("/decide kivarsha/changelog#5 D", "/hold kivarsha/changelog#5",
                        "/question kivarsha/changelog#5"):
            self.assertFalse(self.poll(plan, card, [], [self.comment(81, 5, invalid)])[0])

    def test_command_between_previous_poll_and_receipt_wins_even_after_interrupted_write(self):
        plan, card = self.inbox_fixture()
        original = self.comment(71, 3, "/decide A")
        correction = self.comment(72, 4, "/decide B")
        self.comments.append(original)
        _, calls = self.poll(plan, card, [])
        self.comments.extend([correction, self.comment(73, 5, calls[0][-1], bot=True)])
        self.assertIn("2026-01-03T00:00:00Z", calls[0][-1])
        for folded in (False, True):
            with self.subTest(folded=folded):
                current = (card | {"body": calls[1][-1].removeprefix("body="),
                                   "updated_at": self.comment(74, 6, "")["created_at"]} if folded else card)
                ok, writes = self.poll(plan, current, [])
                self.assertTrue(ok)
                self.assertIn("2026-01-04T00:00:00Z", writes[0][-1])
                self.assertIn(":source:72:B -->", writes[0][-1])
        # A restore raced the correction, and posting its receipt succeeded but collapsing failed.
        restored = card | {"updated_at": self.comment(74, 6, "")["created_at"]}
        ok, writes = self.poll(plan, restored, [])
        self.assertTrue(ok)
        self.comments.append(self.comment(75, 6, writes[0][-1], bot=True))
        ok, retry = self.poll(plan, restored, [])
        self.assertTrue(ok)
        self.assertEqual(len(retry), 1)
        self.assertIn("✅ Decided: B", retry[0][-1])

    def test_tied_reactions_clarify_once_and_removal_resolves_on_canonical_card(self):
        plan, card = self.inbox_fixture()
        first = self.comment(71, 3, "") | {"content": "rocket"}
        second = self.comment(72, 3, "") | {"content": "hooray"}
        ok, calls = self.poll(plan, card, [first, second])
        self.assertFalse(ok)
        notice = self.comment(73, 4, calls[0][-1], bot=True)
        self.assertEqual(self.poll(plan, card, [first, second], [notice]), (False, []))
        ok, calls = self.poll(plan, card, [second], [notice])
        self.assertTrue(ok)
        self.assertIn(":reaction:72:B -->", calls[0][-1])

    def test_source_plan_identity_and_immutability(self):
        published = self.comments[0]
        for changes in ({"user": {"id": 7}}, {"updated_at": "2026-03-01T00:00:00Z"},
                        {"issue_url": self.comments_url(5)}, {"body": "Intro\n" + published["body"]}):
            with self.assertRaises(ValueError):
                decisions.verified_plan(self.repo, 2, [published | changes])

    def test_tampered_card_and_racing_edit_never_receive_receipt(self):
        plan, card = self.inbox_fixture()
        with self.assertRaises(ValueError):
            self.poll(plan, card | {"body": "✅ Decided: A (2026-01-03)\n\n<!-- factory-decision:v2:42 -->"}, [])
        with self.assertRaises(ValueError), patch.object(decisions, "api", side_effect=[[], card | {"body": "edit"}]), \
                patch.object(decisions, "run") as write:
            decisions.reconcile_card(self.repo, 5, plan, self.comments[0], self.comments, [], card, 8)
        write.assert_not_called()

    def test_answered_legacy_issue_5_never_publishes_or_pings(self):
        plan, _ = self.inbox_fixture()
        brief = (f"{plan.question} @kivarsha\n\nA. One\nB. Two\n\nRecommendation: One\n\n"
                 "Reply `/decide A`, `/decide B`, `/decide C` or `/approve`.\n\n<!-- factory-decision:v2:42 -->\n")
        self.comments.extend([self.comment(55, 2, brief, bot=True) | {"issue_url": self.comments_url(5)},
                              self.comment(73, 3, "/decide A")])
        issue = {"number": 5, "user": {"login": "kivarsha"}, "assignees": [{"id": 198982749}],
                 "labels": [{"name": l} for l in ("plan:posted", "needs:decision", "decision:made")]}
        with patch.object(decisions, "api", return_value=[issue]) as api, \
             patch.object(decisions, "comments", return_value=self.comments), \
             patch.object(decisions.decision_inbox, "find_inbox", return_value=None) as lookup, \
             patch.object(decisions, "run") as run, patch.object(decisions.decision_inbox, "ensure_inbox") as create, \
             patch.dict(os.environ, {"GH_REPO": self.repo, "FACTORY_ALLOWED_AUTHORS": '["kivarsha"]',
                                     "FACTORY_ASSIGN_ENABLED": "true"}), patch.object(sys, "argv", ["decisions", "reconcile"]):
            decisions.main()
            self.assertIn("plan%3Aposted", api.call_args.args[0])
            run.assert_called_once_with("issue", "edit", "5", "--repo", self.repo, "--remove-label", "needs:decision")
            create.assert_not_called()
            lookup.assert_called_once_with(self.repo)

    def test_orphan_legacy_card_recovers_when_owner_replied_before_anchor(self):
        plan = decisions.parse_comment(self.comments[0]["body"])
        issue = {"number": 2, "user": {"login": "kivarsha"}, "labels": [{"name": "plan:posted"}], "assignees": []}
        card = self.comment(55, 3, decisions.decision_inbox.card_body(self.repo, 2, plan, 42), bot=True)
        card["issue_url"] = self.comments_url(8)
        self.comments.append(self.comment(72, 4, "/decide B"))
        binding = self.comment(73, 5, decisions.decision_inbox.source_body(self.repo, 8, 42, 55),
                               bot=True) | {"issue_url": self.comments_url(2)}
        with patch.object(decisions, "api", side_effect=[[issue], [], card]), \
             patch.object(decisions, "comments", side_effect=lambda r, n: self.comments if n == 2 else [card]), \
             patch.object(decisions, "run") as run, \
             patch.object(decisions.decision_inbox, "find_inbox", return_value={"number": 8}), \
             patch.object(decisions.decision_inbox, "ensure_inbox", return_value={"number": 8}), \
             patch.object(decisions.decision_inbox, "_post", return_value=binding) as publish, \
             patch.object(decisions.decision_inbox, "notify") as notify, \
             patch.dict(os.environ, {"GH_REPO": self.repo, "FACTORY_ALLOWED_AUTHORS": '["kivarsha"]'}), \
             patch.object(sys, "argv", ["decisions", "reconcile"]):
            decisions.main()
            publish.assert_called_once_with(f"repos/{self.repo}/issues/2/comments", body=binding["body"])
            self.assertIn(":source:72:B -->", run.call_args_list[0].args[-1])
            self.assertEqual(notify.call_args.args[2], [])

    def test_pristine_legacy_commands_migrate_and_new_inbox_answer_dispatches(self):
        plan = decisions.parse_comment(self.comments[0]["body"])
        issue = {"number": 2, "user": {"login": "kivarsha"}, "labels": [{"name": "plan:posted"}], "assignees": []}
        card = self.comment(55, 3, decisions.decision_inbox.card_body(self.repo, 2, plan, 42), bot=True)
        card["issue_url"] = f"https://api.github.com/repos/{self.repo}/issues/8"
        binding = self.comment(56, 3, decisions.decision_inbox.source_body(self.repo, 8, 42, 55),
                               bot=True) | {"issue_url": self.comments_url(2)}
        inbox_entries = []
        with patch.object(decisions, "api", side_effect=[[issue], [], card, [issue], [], card]), \
             patch.object(decisions, "comments", side_effect=lambda r, n: self.comments if n == 2 else inbox_entries), \
             patch.object(decisions, "run") as run, \
             patch.object(decisions.decision_inbox, "ensure_inbox", return_value={"number": 8}), \
             patch.object(decisions.decision_inbox, "_post", side_effect=[card, binding]) as publish, \
             patch.object(decisions.decision_inbox, "notify") as notify, \
             patch.dict(os.environ, {"GH_REPO": self.repo, "FACTORY_ALLOWED_AUTHORS": '["kivarsha"]',
                                     "FACTORY_ASSIGN_ENABLED": "true"}), patch.object(sys, "argv", ["decisions", "reconcile"]):
            decisions.main()
            self.assertEqual(publish.call_count, 2)
            self.assertEqual(notify.call_args.args[2], [(issue, card)])
            self.comments.append(binding)
            inbox_entries.extend([card, self.comment(75, 4, "/approve kivarsha/changelog#2")])
            decisions.main()
            self.assertEqual(publish.call_count, 2)
            self.assertEqual(notify.call_args.args[2], [])
            self.assertEqual(run.call_args.args[:3], ("workflow", "run", "factory-assign.yml"))

    def test_parked_condition_is_bound_to_active_label_event_and_plan(self):
        event = {"id": 91, "event": "labeled", "label": {"name": "factory:parked"},
                 "actor": {"id": 41898282}, "created_at": self.comment(1, 1, "")["created_at"]}
        notice = self.comment(92, 2, "Parked: waiting\nResume when: the owner answers plan comment 42.\n"
                                     "<!-- factory-parked:v1:91 -->", bot=True)
        with patch.object(decisions, "api", return_value=[event]):
            self.assertTrue(decisions.parking_matches(self.repo, 5, [notice], 42))
            self.assertFalse(decisions.parking_matches(self.repo, 5, [notice], 43))
            self.assertFalse(decisions.parking_matches(self.repo, 5, [notice | {"user": {"id": 1}}], 42))

    def test_ack_is_idempotent_and_ambiguous_choice_asks_once(self):
        choice = ("B", 101, "hooray")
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
