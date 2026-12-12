import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_planner import example


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/factory-assign.yml"
FORM = ("### Problem\nSynthetic idea\n### Desired outcome\nSynthetic result\n"
        "### Acceptance criteria\nSynthetic test\n### Sensitive areas\n"
        "- [ ] Data or privacy\n- [ ] Money or billing\n- [ ] Authentication or authorization\n")
LEGACY_COMMANDS = ("Which option? @kivarsha\n\nA. One\nB. Two\n\nRecommendation: One\n\n"
                   "Reply `/decide A`, `/decide B`, `/decide C` or `/approve`.\n\n<!-- factory-decision:v2:42 -->")
LEGACY_REACTIONS = ("Which option?\n\n🚀 A. One\n🎉 B. Two\n👎 Hold\n😕 Question\n\n👍 Recommendation: One @kivarsha\n\n"
                    "React to answer. Comment if you need more.\n\n<!-- factory-decision:v2:42 -->")


class AssignmentWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = subprocess.run(
            ["ruby", "-ryaml", "-rjson", "-e",
             'puts JSON.generate(YAML.safe_load(File.read(ARGV[0]))["jobs"]["assign"]["steps"][0]["run"])',
             str(WORKFLOW)], check=True, stdout=subprocess.PIPE, text=True,
        )
        cls.script = json.loads(source.stdout)

    def run_assignment(self, issue, comments, edited_at=None, missing_assignment=False,
                       sweep_failure=False, sweep_read_failure=False, expected_model="gpt-6.2-sol",
                       missing_model=False, reactions=None, invalid_reactions=False,
                       inbox=None, cards=(), next_reactions=None, next_comments=None, next_issue=None,
                       live_card=None, inboxes=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def at_issue(items, number):
                return [{"issue_url": f"https://api.github.com/repos/kivarsha/changelog/issues/{number}"} | c
                        for c in items]
            (root / "issue.json").write_text(json.dumps(issue))
            (root / "comments.json").write_text(json.dumps([at_issue(comments, 7)]))
            (root / "second_comments.json").write_text(json.dumps([at_issue(comments, 8)]))
            (root / "reactions.json").write_text(json.dumps([reactions or []]))
            (root / "inbox.json").write_text(json.dumps(inbox))
            (root / "inboxes.json").write_text(json.dumps([inboxes if inboxes is not None else ([inbox] if inbox else [])]))
            (root / "cards.json").write_text(json.dumps([at_issue(cards, 77)]))
            for item in at_issue(comments, 7) + at_issue(cards, 77):
                if "id" in item:
                    (root / f'live_{item["id"]}.json').write_text(json.dumps(item))
            if live_card:
                (root / f'live_{live_card["id"]}.json').write_text(json.dumps(at_issue([live_card], 77)[0]))
            for name, changes in (("comments", next_comments), ("reactions", next_reactions)):
                if changes is not None:
                    (root / f"next_{name}.json").write_text(json.dumps([
                        at_issue(changes, 7) if name == "comments" else changes]))
            if next_issue is not None:
                (root / "next_issue.json").write_text(json.dumps(next_issue))
            (root / "edits.json").write_text(json.dumps({"data": {"repository": {"issue": {"lastEditedAt": edited_at}}}}))
            mock = root / "gh"
            mock.write_text(
                "#!/bin/sh\n"
                "read_fixture() {\n"
                "  cat \"$FIXTURE_ROOT/$1.json\"\n"
                "  if [ -f \"$FIXTURE_ROOT/next_$1.json\" ]; then "
                "mv \"$FIXTURE_ROOT/next_$1.json\" \"$FIXTURE_ROOT/$1.json\"; fi\n"
                "}\n"
                "case \"$*\" in\n"
                "  *--input*) cat > \"$FIXTURE_ROOT/payload.json\"; touch \"$FIXTURE_ROOT/assigned\"; "
                "case \"$*\" in *issues/8/assignees*) touch \"$FIXTURE_ROOT/second\"; "
                "printf '%s\\n' '{\"assignees\":[{\"id\":198982749}]}' ;; "
                "*) printf '%s\\n' \"$ASSIGNMENT_RESPONSE\" ;; esac ;;\n"
                "  *graphql*) cat \"$FIXTURE_ROOT/edits.json\" ;;\n"
                "  *issues/77/comments?*) cat \"$FIXTURE_ROOT/cards.json\" ;;\n"
                "  *issues/8/comments?*) cat \"$FIXTURE_ROOT/second_comments.json\" ;;\n"
                "  *issues/77) cat \"$FIXTURE_ROOT/inbox.json\" ;;\n"
                "  *reactions\\?*) read_fixture reactions ;;\n"
                '  *issues/comments/*) cat "$FIXTURE_ROOT/live_${2##*/}.json" ;;\n'
                "  *comments\\?*) read_fixture comments ;;\n"
                "  *'issues?state=open'*) printf '%s\\n' '[[{\"number\":7},{\"number\":8}]]' ;;\n"
                "  *'issues?state=all'*) cat \"$FIXTURE_ROOT/inboxes.json\" ;;\n"
                "  *issues/7*) if [ \"$READ_FAILURE\" = 1 ]; then exit 1; fi; read_fixture issue ;;\n"
                "  *) cat \"$FIXTURE_ROOT/issue.json\" ;;\n"
                "esac\n"
            )
            mock.chmod(0o755)
            env = os.environ | {
                "PATH": f"{root}:{os.environ['PATH']}", "FIXTURE_ROOT": str(root),
                "GH_REPO": "kivarsha/changelog",
                "EVENT_NAME": "workflow_run" if sweep_failure or sweep_read_failure else "issue_comment",
                "ISSUE_NUMBER": "7", "ALLOWED_AUTHORS": '["kivarsha"]',
                "IMPLEMENTER_MODEL": "" if missing_model else "gpt-6.2-sol",
                "SENSITIVE_MODEL": "gpt-6.2-astra",
                "READ_FAILURE": "1" if sweep_read_failure else "0",
                "ASSIGNMENT_RESPONSE": json.dumps({"assignees": [] if missing_assignment or sweep_failure else [
                    {"id": 198982749, "login": "copilot-swe-agent[bot]"}]}),
            }
            result = subprocess.run(["bash", "-c", self.script], env=env, capture_output=True, text=True)
            if missing_assignment or sweep_failure or sweep_read_failure or missing_model or invalid_reactions:
                self.assertNotEqual(result.returncode, 0)
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
            if sweep_failure or sweep_read_failure:
                self.assertTrue((root / "second").exists())
            if (root / "assigned").exists():
                payload = json.loads((root / "payload.json").read_text())
                self.assertEqual(payload["agent_assignment"]["model"], expected_model)
            return (root / "assigned").exists()

    def fixture(self, decision=False):
        issue = {
            "state": "open", "title": "Synthetic idea", "body": FORM, "user": {"login": "kivarsha"},
            "labels": [{"name": "plan:posted"}], "assignees": [],
        }
        data = example()
        if decision:
            data.update(decision_needed=True, question="Which option?", options=["One", "Two"], recommendation="One")
            issue["labels"].append({"name": "needs:decision"})
        plan = "Factory plan (v1)\n```json\n" + json.dumps(data) + "\n```"
        bot = {"id": 41898282}
        comments = [
            {"id": 42, "user": bot, "body": plan, "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"},
            {"user": bot, "body": "<!-- factory-input:v2:" + hashlib.sha256(issue["title"].encode()).hexdigest()
             + ":" + hashlib.sha256(FORM.encode()).hexdigest() + " -->",
             "created_at": "2026-01-02T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z"},
        ]
        if decision:
            comments.append({"id": 44, "user": bot, "body": LEGACY_COMMANDS,
                             "created_at": "2026-01-02T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z"})
        return issue, comments

    def test_routine_plan_and_changed_issue(self):
        issue, comments = self.fixture()
        self.assertTrue(self.run_assignment(issue, comments))
        self.assertFalse(self.run_assignment(issue, comments, missing_model=True))
        self.assertFalse(self.run_assignment(issue | {"body": FORM + "changed"}, comments))
        self.assertFalse(self.run_assignment(issue | {"title": "Different idea"}, comments))
        self.run_assignment(issue, comments, missing_assignment=True)
        self.run_assignment(issue, comments, sweep_failure=True)
        self.run_assignment(issue, comments, sweep_read_failure=True)
        self.assertFalse(self.run_assignment(issue, comments, "2026-01-03T00:00:00Z"))
        for label in ("factory:halt", "factory:parked", "factory:rejected"):
            with self.subTest(label=label):
                self.assertFalse(self.run_assignment(issue | {"labels": issue["labels"] + [{"name": label}]}, comments))
        self.assertFalse(self.run_assignment(issue | {"assignees": [{"login": "copilot-swe-agent[bot]"}]}, comments))
        self.assertFalse(self.run_assignment(issue | {"user": {"login": "outsider"}}, comments))
        self.assertFalse(self.run_assignment(issue, comments + [comments[0]]))
        bad_plan = json.loads(json.dumps(comments))
        bad_plan[0]["body"] = bad_plan[0]["body"].replace('"risk": "low"', '"risk": "high"')
        made = issue | {"labels": issue["labels"] + [{"name": "decision:made"}]}
        self.assertFalse(self.run_assignment(issue, bad_plan))
        self.assertFalse(self.run_assignment(made, bad_plan))
        sensitive = FORM.replace("[ ] Data", "[x] Data")
        comments[1]["body"] = ("<!-- factory-input:v2:" + hashlib.sha256(issue["title"].encode()).hexdigest()
                               + ":" + hashlib.sha256(sensitive.encode()).hexdigest() + " -->")
        self.assertFalse(self.run_assignment(issue | {"body": sensitive}, comments))
        self.assertFalse(self.run_assignment(made | {"body": sensitive}, comments))

    def test_decision_needs_a_later_unedited_owner_reply(self):
        issue, comments = self.fixture(decision=True)
        self.assertFalse(self.run_assignment(issue, comments))
        reply = {"id": 101, "user": {"login": "kivarsha"}, "body": "/decide B",
                 "created_at": "2026-01-03T00:00:00Z", "updated_at": "2026-01-03T00:00:00Z"}
        self.assertTrue(self.run_assignment(issue, comments + [reply], expected_model="gpt-6.2-astra"))
        self.assertFalse(self.run_assignment(issue, [comments[0] | {"id": 43}, *comments[1:], reply]))
        self.assertFalse(self.run_assignment(issue, comments + [reply, reply | {"body": "/decide A"}]))
        self.assertFalse(self.run_assignment(issue, comments + [reply, reply | {"id": 102}]))
        newer = reply | {"id": 103, "created_at": "2026-01-05T00:00:00Z", "updated_at": "2026-01-05T00:00:00Z"}
        self.assertFalse(self.run_assignment(issue, comments + [reply, newer | {"body": "/approve"}]))
        self.assertTrue(self.run_assignment(issue, comments + [reply, reply], expected_model="gpt-6.2-astra"))
        self.assertFalse(self.run_assignment(issue, comments + [reply | {"body": "/decide C"}]))
        self.assertFalse(self.run_assignment(issue, comments + [reply | {"body": "Example:\n/decide B\nNot approval."}]))
        self.assertFalse(self.run_assignment(issue, comments + [reply | {"updated_at": "2026-01-04T00:00:00Z"}]))
        issue["labels"] = [{"name": "plan:posted"}]
        self.assertFalse(self.run_assignment(issue, comments + [reply]))
        issue["labels"].append({"name": "decision:made"})
        self.assertFalse(self.run_assignment(issue, comments))
        self.assertTrue(self.run_assignment(issue, comments + [reply], expected_model="gpt-6.2-astra"))
        rejection = reply | {"body": " \t/reject\r\n\x1c", "user": {"login": "KIVARSHA"}}
        self.assertFalse(self.run_assignment(issue, comments + [rejection]))
        self.assertFalse(self.run_assignment(issue, comments + [reply, rejection]))
        self.assertFalse(self.run_assignment(issue, comments + [reply], next_comments=comments))
        halted = issue | {"labels": issue["labels"] + [{"name": "factory:halt"}]}
        self.assertFalse(self.run_assignment(issue, comments + [reply], next_issue=halted))
        parked = issue | {"labels": issue["labels"] + [{"name": "factory:parked"}]}
        self.assertFalse(self.run_assignment(parked, comments + [reply]))
        routine_issue, routine_comments = self.fixture()
        self.assertTrue(self.run_assignment(routine_issue, routine_comments, next_issue=issue,
                                            next_comments=comments + [reply], expected_model="gpt-6.2-astra"))

    def test_reaction_requires_live_owner_choice_and_matching_ack(self):
        issue, comments = self.fixture(decision=True)
        comments[-1]["body"] = LEGACY_REACTIONS
        ack = {"user": {"id": 41898282}, "body": "<!-- factory-reaction-ack:v1:42:101 -->",
               "created_at": "2026-01-03T00:01:00Z", "updated_at": "2026-01-03T00:01:00Z"}
        reaction = {"id": 101, "user": {"login": "kivarsha"}, "content": "hooray",
                    "created_at": "2026-01-03T00:00:00Z"}
        self.assertFalse(self.run_assignment(issue, comments, reactions=[reaction]))
        self.assertTrue(self.run_assignment(issue, comments + [ack], reactions=[reaction],
                                            expected_model="gpt-6.2-astra"))
        for invalid in (
            reaction | {"user": {"login": "outsider"}},
            reaction | {"content": "heart"},
            reaction | {"content": "-1"},
            reaction | {"content": "confused"},
            reaction | {"created_at": "2026-01-01T00:00:00Z"},
        ):
            self.assertFalse(self.run_assignment(issue, comments + [ack], reactions=[invalid]))
        tied = reaction | {"id": 102, "content": "rocket"}
        self.assertFalse(self.run_assignment(issue, comments + [ack], reactions=[reaction, tied]))
        newer = reaction | {"id": 103, "content": "-1", "created_at": "2026-01-04T00:00:00Z"}
        command = {"id": 102, "user": {"login": "kivarsha"}, "body": "/decide A",
                   "created_at": "2026-01-02T12:00:00Z", "updated_at": "2026-01-02T12:00:00Z"}
        self.assertTrue(self.run_assignment(issue, comments + [ack, command], reactions=[reaction],
                                            expected_model="gpt-6.2-astra"))
        self.assertFalse(self.run_assignment(issue, comments + [ack, command], reactions=[reaction, newer]))
        invalid_command = command | {"body": "/decide C", "created_at": "2026-01-05T00:00:00Z",
                                     "updated_at": "2026-01-05T00:00:00Z"}
        self.assertFalse(self.run_assignment(issue, comments + [ack, command, invalid_command], reactions=[reaction]))
        self.assertFalse(self.run_assignment(issue, comments + [ack], reactions=[
            reaction, reaction | {"id": 102, "created_at": None}
        ], invalid_reactions=True))

    def bound_fixture(self, kind="reaction", letter="A"):
        issue, entries = self.fixture(decision=True)
        issue["labels"] = [{"name": "plan:posted"}, {"name": "decision:made"}]
        bot = entries[0]["user"]
        inbox = {"number": 77, "title": "Decisions", "body": "<!-- factory-decisions-inbox:v1 -->",
                 "user": bot, "state": "open"}
        link = entries.pop() | {"id": 61, "body": (
            "Decision: https://github.com/kivarsha/changelog/issues/77#issuecomment-60\n\n"
            "<!-- factory-inbox:v1:42:77:60 -->")}
        card = link | {"id": 60, "updated_at": "2026-01-03T00:02:00Z",
                       "body": f"✅ Decided: {letter} (2026-01-03)\n\n<!-- factory-decision:v2:42 -->"}
        reply = {"id": 100, "user": {"login": "kivarsha"}, "created_at": "2026-01-03T00:00:00Z",
                 "updated_at": "2026-01-03T00:00:00Z"}
        receipt = {"id": 101, "user": bot, "created_at": "2026-01-03T00:01:00Z",
                   "updated_at": "2026-01-03T00:01:00Z", "body": (
                       f"Recorded your choice: {letter} (2026-01-03T00:00:00Z).\n\n"
                       f"<!-- factory-answer:v1:42:60:{kind}:100:{letter} -->")}
        return (issue, entries + [link, receipt], card, reply,
                {"inbox": inbox, "expected_model": "gpt-6.2-astra"})

    def test_inbox_reaction_needs_live_receipt_and_source_bound_card(self):
        issue, entries, card, event, args = self.bound_fixture()
        reaction = event | {"content": "+1"}
        entries[-2]["body"] += "\n"
        args["reactions"] = [reaction]
        self.assertTrue(self.run_assignment(issue, entries, cards=[card], **args))
        for bad in [card | {"id": 59}, card | {"user": {"id": 9}},
                    card | {"created_at": "2026-01-03T00:00:00Z"},
                    card | {"updated_at": card["created_at"]},
                    card | {"body": card["body"].replace("A (", "B (")},
                    card | {"body": card["body"] + "\nExtra"}]:
            self.assertFalse(self.run_assignment(issue, entries, cards=[bad], **args), bad)
        self.assertFalse(self.run_assignment(issue, entries, cards=[card], live_card=card | {"body": ""}, **args))
        for bad_inbox in ({"state": "closed"}, {"title": "Fake"}, {"body": ""}, {"user": {"id": 9}},
                          {"pull_request": {}}):
            self.assertFalse(self.run_assignment(issue, entries, cards=[card],
                                                 **(args | {"inbox": args["inbox"] | bad_inbox})))
        for bad_link in ({"updated_at": event["created_at"]}, {"id": 55},
                         {"body": entries[-2]["body"].replace("77#issuecomment", "78#issuecomment")}):
            self.assertFalse(self.run_assignment(issue, entries[:2] + [entries[-2] | bad_link, entries[-1]],
                                                 cards=[card], **args))
        for extra in ([], [entries[-1] | {"updated_at": "2026-01-05T00:00:00Z"}],
                      [entries[-1] | {"body": entries[-1]["body"].replace("00:00:00Z", "00:00:01Z")}],
                      [entries[-1] | {"body": entries[-1]["body"].replace("reaction:100:", "inbox:100:")}],
                      [entries[-1], entries[-1] | {"id": 102, "body": entries[-1]["body"].replace(":100:", ":99:")}]):
            self.assertFalse(self.run_assignment(issue, entries[:-1] + extra, cards=[card], **args))
        self.assertFalse(self.run_assignment(issue, entries, cards=[card], **(args | {"reactions": []})))

    def test_owner_correction_during_receipt_write(self):
        issue, entries, card, event, args = self.bound_fixture()
        newer = event | {"id": 102, "created_at": "2026-01-03T00:00:10Z", "content": "hooray"}
        args["reactions"] = [event | {"content": "rocket"}, newer]
        self.assertFalse(self.run_assignment(issue, entries, cards=[card], **args))
        corrected = entries[-1] | {"id": 103, "body": (
            "Recorded your choice: B (2026-01-03T00:00:10Z).\n\n<!-- factory-answer:v1:42:60:reaction:102:B -->")}
        updated = card | {"body": card["body"].replace("A (", "B (")}
        self.assertTrue(self.run_assignment(issue, entries + [corrected], cards=[updated], **args))
        self.assertFalse(self.run_assignment(issue, entries + [corrected], cards=[card],
                                             **(args | {"reactions": args["reactions"][:1]})))
        delayed = entries[-1] | {"id": 105}
        self.assertFalse(self.run_assignment(issue, entries[:-1] + [corrected, delayed], cards=[updated], **args))

    def test_recorded_pause_survives_retraction_before_card_restore(self):
        issue, entries, card, event, args = self.bound_fixture()
        args["reactions"] = [event | {"content": "rocket"}]
        messages = {"hold": "You put this decision on hold.",
                    "ambiguous": "Two answers arrived together. Leave only your choice. If the card reopened, send it again."}
        for kind, seconds, expected in (("hold", "11", False), ("hold", "00", False),
                                        ("ambiguous", "11", False), ("ambiguous", "00", True)):
            pause = entries[-1] | {"id": 104, "body": (
                f"#7: {messages[kind]}\n\n<!-- factory-inbox-status:v1:42:60:{kind}:2026-01-03T00:00:{seconds}+00:00 -->")}
            self.assertEqual(self.run_assignment(issue, entries, cards=[card, pause], **args),
                             expected, (kind, seconds))

    def test_partial_reconciliation_never_authorizes_assignment(self):
        issue, entries, card, event, args = self.bound_fixture()
        args["reactions"] = [event | {"content": "rocket"}]
        canonical = ("Which option?\n\n🚀 A. One\n🎉 B. Two\n👎 Hold\n😕 Question\n\n👍 Recommendation: A\n\n"
                     "React to answer. Comment if you need more.\n\n"
                     "Source: https://github.com/kivarsha/changelog/issues/7#issuecomment-42\n\n"
                     "<!-- factory-decision:v2:42 -->")
        for updated in (card["created_at"], card["updated_at"]):
            self.assertFalse(self.run_assignment(issue, entries,
                                                 cards=[card | {"body": canonical, "updated_at": updated}], **args))
        for names in (["plan:posted"], ["plan:posted", "needs:decision"],
                      ["plan:posted", "decision:made", "needs:decision"]):
            self.assertFalse(self.run_assignment(issue | {"labels": [{"name": n} for n in names]}, entries,
                                                 cards=[card], **args))
        self.assertTrue(self.run_assignment(issue, entries, cards=[card], **args))

    def test_targeted_inbox_commands_compete_with_source_and_reactions(self):
        issue, entries, card, event, args = self.bound_fixture("inbox", "B")
        command = event | {"body": "/decide kivarsha/changelog#7 B"}
        self.assertTrue(self.run_assignment(issue, entries, cards=[card, command], **args))
        for body in ("/decide B", "/decide B #7", "/decide kivarsha/changelog#8 B", "/decide other/repo#7 B",
                     "/decide kivarsha/changelog#7 C"):
            self.assertFalse(self.run_assignment(issue, entries, cards=[card, command | {"body": body}], **args), body)
        tied = event | {"id": 200, "body": "/decide B"}
        self.assertFalse(self.run_assignment(issue, entries + [tied], cards=[card, command], **args))
        earlier = "2026-01-02T03:00:00Z"
        for site in ("inbox", "source"):
            veto = event | {"id": 99, "created_at": earlier, "updated_at": earlier,
                            "body": "/reject" + (" kivarsha/changelog#7" if site == "inbox" else "")}
            self.assertFalse(self.run_assignment(issue, entries + ([veto] if site == "source" else []),
                                                 cards=[card, command] + ([veto] if site == "inbox" else []), **args))
        self.assertFalse(self.run_assignment(issue | {"labels": issue["labels"] + [{"name": "factory:parked"}]},
                                             entries, cards=[card, command], **args))
        source_receipt = entries[-1] | {"body": entries[-1]["body"].replace(":inbox:", ":source:")}
        self.assertTrue(self.run_assignment(issue, entries[:-1] + [source_receipt, tied | {"id": 100}],
                                            cards=[card], **args))

    def test_scoped_commands_only_authorize_the_exact_inbox_target(self):
        issue, entries, card, event, args = self.bound_fixture("inbox")
        for verb, choice in (("/decide", " A"), ("/approve", "")):
            for target in ("#7", "kivarsha/changelog#7", "#70", "#07", "other/changelog#7",
                           "kivarsha/other#7", "kivarsha/changelog#70"):
                with self.subTest(verb=verb, target=target):
                    command = event | {"body": f"{verb} {target}{choice}"}
                    matches = target in ("#7", "kivarsha/changelog#7")
                    self.assertEqual(self.run_assignment(issue, entries, cards=[card, command], **args), matches)
                    if matches:
                        receipt = entries[-1] | {"body": entries[-1]["body"].replace(":inbox:", ":source:")}
                        self.assertFalse(self.run_assignment(issue, entries[:-1] + [command, receipt], cards=[card], **args))

    def test_multiline_inbox_hold_supersedes_approval_only_on_its_target(self):
        issue, entries, card, event, args = self.bound_fixture("inbox")
        approved = event | {"body": "/approve #7"}
        later = "2026-01-03T00:03:00Z"
        for target, assign in (("#7", False), ("kivarsha/changelog#7", False), ("#70", True)):
            with self.subTest(target=target):
                hold = event | {"id": 102, "created_at": later, "updated_at": later, "body": f"/hold {target}\nreason"}
                self.assertEqual(self.run_assignment(issue, entries, cards=[card, approved, hold], **args), assign)

    def test_rechecks_decision_before_assignment(self):
        issue, entries, card, event, args = self.bound_fixture()
        args.update(cards=[card], reactions=[event | {"content": "rocket"}])
        for content in ("-1", "confused", "heart"):
            later = event | {"id": 105, "created_at": "2026-01-04T00:00:00Z", "content": content}
            self.assertFalse(self.run_assignment(issue, entries, next_reactions=args["reactions"] + [later], **args))
        self.assertFalse(self.run_assignment(issue, entries, next_reactions=[], **args))
        self.assertFalse(self.run_assignment(issue, entries, next_comments=entries[:-1], **args))

    def test_only_unanswered_command_brief_can_migrate_to_inbox(self):
        issue, entries, card, event, args = self.bound_fixture()
        args.update(cards=[card], reactions=[event | {"content": "rocket"}])
        legacy = self.fixture(decision=True)[1][-1] | {
            "created_at": "2026-01-01T04:00:00Z", "updated_at": "2026-01-01T04:00:00Z"}
        self.assertTrue(self.run_assignment(issue, entries + [legacy], **args))
        old_answer = event | {"body": "/approve", "created_at": "2026-01-01T06:00:00Z",
                              "updated_at": "2026-01-01T06:00:00Z"}
        for extra in ([legacy, old_answer], [legacy, legacy], [legacy | {"body": LEGACY_REACTIONS}],
                      [legacy | {"updated_at": card["created_at"]}], [legacy | {"id": card["id"]}],
                      [legacy | {"body": LEGACY_COMMANDS.replace("v2:42", "v2:1")}]):
            self.assertFalse(self.run_assignment(issue, entries + extra, **args))

    def test_missing_source_binding_cannot_hide_orphan_inbox_card(self):
        issue, entries, card, event, args = self.bound_fixture()
        legacy = self.fixture(decision=True)[1][-1]
        approved = entries[:2] + [legacy, event | {"body": "/approve"}]
        args["reactions"] = [event | {"id": 111, "created_at": "2026-01-04T00:00:00Z", "content": "-1"}]
        self.assertTrue(self.run_assignment(issue, approved, **args))
        orphan = card | {"body": "Source: https://github.com/kivarsha/changelog/issues/7#issuecomment-42\n\n"
                         "<!-- factory-decision:v2:42 -->", "updated_at": card["created_at"]}
        self.assertFalse(self.run_assignment(issue, approved, cards=[orphan], **args))
        self.assertFalse(self.run_assignment(issue, approved, cards=[card], **args))
        self.assertFalse(self.run_assignment(issue, approved + [entries[-1]], **args))
        self.assertFalse(self.run_assignment(issue, approved, inboxes=[args["inbox"], args["inbox"] | {"number": 78}],
                                             **args))

    def test_legacy_prose_approval_does_not_authorize_an_inbox_card(self):
        issue, entries = self.fixture(decision=True)
        reply = {"id": 100, "user": {"login": "kivarsha"}, "body": "/approve",
                 "created_at": "2026-01-03T00:00:00Z", "updated_at": "2026-01-03T00:00:00Z"}
        prose = entries[0] | {"body": entries[0]["body"].replace('"recommendation": "One"',
                                                                 '"recommendation": "Discuss both"')}
        legacy = entries[-1] | {"body": LEGACY_COMMANDS.replace("Recommendation: One", "Recommendation: Discuss both")}
        self.assertTrue(self.run_assignment(issue, [prose, entries[1], legacy, reply], expected_model="gpt-6.2-astra"))
        issue, entries, card, event, args = self.bound_fixture("inbox", "B")
        command = event | {"body": "/approve kivarsha/changelog#7"}
        for text, expected in (("Choose B", True), ("B: Two", True), ("Two", True),
                               ("Consider B", False), ("Choose C", False)):
            plan = entries[0] | {"body": entries[0]["body"].replace('"recommendation": "One"',
                                                                    f'"recommendation": "{text}"')}
            self.assertEqual(self.run_assignment(issue, [plan, *entries[1:]], cards=[card, command], **args),
                             expected, text)


if __name__ == "__main__":
    unittest.main()
