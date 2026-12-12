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
                       missing_model=False, reactions=None, invalid_reactions=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "issue.json").write_text(json.dumps(issue))
            (root / "comments.json").write_text(json.dumps([comments]))
            (root / "reactions.json").write_text(json.dumps([reactions or []]))
            (root / "edits.json").write_text(json.dumps({"data": {"repository": {"issue": {"lastEditedAt": edited_at}}}}))
            mock = root / "gh"
            mock.write_text(
                "#!/bin/sh\n"
                "case \"$*\" in\n"
                "  *--input*) cat > \"$FIXTURE_ROOT/payload.json\"; touch \"$FIXTURE_ROOT/assigned\"; "
                "case \"$*\" in *issues/8/assignees*) touch \"$FIXTURE_ROOT/second\"; "
                "printf '%s\\n' '{\"assignees\":[{\"id\":198982749}]}' ;; "
                "*) printf '%s\\n' \"$ASSIGNMENT_RESPONSE\" ;; esac ;;\n"
                "  *graphql*) cat \"$FIXTURE_ROOT/edits.json\" ;;\n"
                "  *reactions?*) cat \"$FIXTURE_ROOT/reactions.json\" ;;\n"
                "  *comments?*) cat \"$FIXTURE_ROOT/comments.json\" ;;\n"
                "  *'issues?state=open'*) printf '%s\\n' '[[{\"number\":7},{\"number\":8}]]' ;;\n"
                "  *issues/7*) if [ \"$READ_FAILURE\" = 1 ]; then exit 1; fi; cat \"$FIXTURE_ROOT/issue.json\" ;;\n"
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
            comments.append({"user": bot, "body": "<!-- factory-decision:v2:42 -->",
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
        self.assertFalse(self.run_assignment(issue | {"labels": issue["labels"] + [{"name": "factory:halt"}]}, comments))
        self.assertFalse(self.run_assignment(issue | {"assignees": [{"login": "copilot-swe-agent[bot]"}]}, comments))
        self.assertFalse(self.run_assignment(issue | {"user": {"login": "outsider"}}, comments))
        self.assertFalse(self.run_assignment(issue, comments + [comments[0]]))
        bad_plan = json.loads(json.dumps(comments))
        bad_plan[0]["body"] = bad_plan[0]["body"].replace('"risk": "low"', '"risk": "high"')
        self.assertFalse(self.run_assignment(issue, bad_plan))
        sensitive = FORM.replace("[ ] Data", "[x] Data")
        comments[1]["body"] = ("<!-- factory-input:v2:" + hashlib.sha256(issue["title"].encode()).hexdigest()
                               + ":" + hashlib.sha256(sensitive.encode()).hexdigest() + " -->")
        self.assertFalse(self.run_assignment(issue | {"body": sensitive}, comments))

    def test_decision_needs_a_later_unedited_owner_reply(self):
        issue, comments = self.fixture(decision=True)
        self.assertFalse(self.run_assignment(issue, comments))
        reply = {"user": {"login": "kivarsha"}, "body": "/decide B",
                 "created_at": "2026-01-03T00:00:00Z", "updated_at": "2026-01-03T00:00:00Z"}
        self.assertTrue(self.run_assignment(issue, comments + [reply], expected_model="gpt-6.2-astra"))
        self.assertFalse(self.run_assignment(issue, [comments[0] | {"id": 43}, *comments[1:], reply]))
        self.assertFalse(self.run_assignment(issue, comments + [reply, reply | {"body": "/decide A"}]))
        self.assertTrue(self.run_assignment(issue, comments + [reply, reply], expected_model="gpt-6.2-astra"))
        self.assertFalse(self.run_assignment(issue, comments + [reply | {"body": "/decide C"}]))
        self.assertFalse(self.run_assignment(issue, comments + [reply | {"updated_at": "2026-01-04T00:00:00Z"}]))
        issue["labels"] = [{"name": "plan:posted"}]
        self.assertFalse(self.run_assignment(issue, comments + [reply]))

    def test_reaction_requires_live_owner_choice_and_matching_ack(self):
        issue, comments = self.fixture(decision=True)
        comments[-1]["id"] = 44
        comments[-1]["body"] += "\nReact to answer. Comment if you need more."
        ack = {"user": {"id": 41898282}, "body": "<!-- factory-reaction-ack:v1:42:101 -->",
               "created_at": "2026-01-03T00:01:00Z", "updated_at": "2026-01-03T00:01:00Z"}
        reaction = {"id": 101, "user": {"login": "kivarsha"}, "content": "tada",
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
        command = {"user": {"login": "kivarsha"}, "body": "/decide A",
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


if __name__ == "__main__":
    unittest.main()
