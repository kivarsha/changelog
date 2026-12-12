import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_planner import example
from tests.test_assignment_isolation import load_workflow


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
                       missing_model=False, final_comments=None, final_issue=None,
                       queue=None, pulls=None, files=None, linked=None, passes=1,
                       expected_order=None, limit=3, major=False, other_comments=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "issue.json").write_text(json.dumps(issue))
            (root / "comments.json").write_text(json.dumps([comments]))
            if other_comments is not None:
                (root / "other-comments.json").write_text(json.dumps([other_comments]))
            if final_comments is not None:
                (root / "final-comments.json").write_text(json.dumps([final_comments]))
            if final_issue is not None:
                (root / "final-issue.json").write_text(json.dumps(final_issue))
            (root / "edits.json").write_text(json.dumps({"data": {"repository": {"issue": {"lastEditedAt": edited_at}}}}))
            if queue is None:
                queue = [{"number": 7, "labels": [{"name": "plan:posted"}]}]
                if sweep_failure or sweep_read_failure:
                    queue.append(queue[0] | {"number": 8})
            (root / "queue.json").write_text(json.dumps([queue]))
            for pull in pulls or []:
                (root / f"pull-{pull['number']}.json").write_text(json.dumps(pull))
            (root / "pulls.json").write_text(json.dumps([pulls or []]))
            for number, paths in (files or {}).items():
                (root / f"files-{number}.json").write_text(json.dumps([[{"filename": path} for path in paths]]))
            (root / "linked.json").write_text(json.dumps({"data": {"repository": {"issue": linked}}}))
            mock = root / "gh"
            mock.write_text(
                "#!/bin/sh\n"
                "read_fixture() {\n"
                "  cat \"$FIXTURE_ROOT/$1.json\"\n"
                "  if [ -f \"$FIXTURE_ROOT/final-$1.json\" ]; then "
                "mv \"$FIXTURE_ROOT/final-$1.json\" \"$FIXTURE_ROOT/$1.json\"; fi\n"
                "}\n"
                "case \"$*\" in\n"
                "  *--input*) number=${4%/assignees}; number=${number##*/}; "
                "cat > \"$FIXTURE_ROOT/payload.json\"; echo \"$number\" >> \"$FIXTURE_ROOT/assigned\"; "
                "if [ \"$number\" = 7 ]; then response=$ASSIGNMENT_RESPONSE; "
                "else response='{\"assignees\":[{\"id\":198982749}]}'; fi; "
                "jq --argjson n \"$number\" --argjson response \"$response\" "
                "'map(map(if .number == $n then .assignees = $response.assignees else . end))' "
                "\"$FIXTURE_ROOT/queue.json\" > \"$FIXTURE_ROOT/next.json\"; "
                "mv \"$FIXTURE_ROOT/next.json\" \"$FIXTURE_ROOT/queue.json\"; echo \"$response\" ;;\n"
                "  *graphql*closedByPullRequestsReferences*) read_fixture linked ;;\n"
                "  *graphql*) cat \"$FIXTURE_ROOT/edits.json\" ;;\n"
                "  *issues/8/comments?*) if [ -f \"$FIXTURE_ROOT/other-comments.json\" ]; then "
                "read_fixture other-comments; else read_fixture comments; fi ;;\n"
                "  *comments?*) read_fixture comments ;;\n"
                "  *'issues?state=all'*) read_fixture queue ;;\n"
                "  *'issues?state=open'*) read_fixture queue ;;\n"
                "  *'pulls?state=open'*) read_fixture pulls ;;\n"
                "  *'/files?'*) number=${4%/files*}; read_fixture \"files-${number##*/}\" ;;\n"
                "  *'/pulls/'*) read_fixture \"pull-${2##*/}\" ;;\n"
                "  *issues/7*) if [ \"$READ_FAILURE\" = 1 ]; then exit 1; fi; read_fixture issue ;;\n"
                "  *issues/8*|*issues/9*) read_fixture issue ;;\n"
                "  *) exit 1 ;;\n"
                "esac\n"
            )
            mock.chmod(0o755)
            env = os.environ | {
                "PATH": f"{root}:{os.environ['PATH']}", "FIXTURE_ROOT": str(root),
                "GH_REPO": "kivarsha/changelog",
                "ASSIGN_LIMIT": str(limit), "ALLOWED_AUTHORS": '["kivarsha"]',
                "IMPLEMENTER_MODEL": "" if missing_model else "gpt-6.2-sol",
                "SENSITIVE_MODEL": "gpt-6.2-astra",
                "DEPENDABOT_MODEL": "" if major and missing_model else "major-policy-model",
                "READ_FAILURE": "1" if sweep_read_failure else "0",
                "ASSIGNMENT_RESPONSE": json.dumps({"assignees": [] if missing_assignment or sweep_failure else [
                    {"id": 198982749, "login": "copilot-swe-agent[bot]"}]}),
            }
            for _ in range(passes):
                result = subprocess.run(["bash", "-c", self.script], env=env, capture_output=True, text=True)
                if missing_assignment or sweep_failure or sweep_read_failure or missing_model:
                    self.assertNotEqual(result.returncode, 0)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
            if sweep_failure:
                expected_order = [7]
            if sweep_read_failure:
                expected_order = [8]
            if expected_order is not None:
                assigned = root / "assigned"
                self.assertEqual([int(n) for n in assigned.read_text().splitlines()] if assigned.exists() else [],
                                 expected_order)
            if (root / "assigned").exists():
                payload = json.loads((root / "payload.json").read_text())
                self.assertEqual(payload["agent_assignment"]["model"], expected_model)
                if major:
                    self.assertIn("Factory major review complete.", payload["agent_assignment"]["custom_instructions"])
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

    def queue_item(self, number, *labels, **fields):
        return {"number": number, "created_at": f"2026-01-{number:02d}T00:00:00Z",
                "labels": [{"name": label} for label in (labels or ("plan:posted",))]} | fields

    def copilot_pull(self, **fields):
        return {"number": 10, "user": {"id": 198982749}, "labels": [],
                "created_at": "2026-01-10T00:00:00Z"} | fields

    def test_competing_triggers_share_lock_and_count_assignments_before_pr_creation(self):
        workflow = load_workflow(WORKFLOW)
        job = workflow["jobs"]["assign"]
        self.assertEqual(job["concurrency"], {"group": "factory-assign", "cancel-in-progress": False})
        self.assertEqual(job["steps"][0]["env"]["ASSIGN_LIMIT"], "${{ vars.FACTORY_MAX_IN_FLIGHT || '3' }}")
        relay = load_workflow(WORKFLOW.with_name("factory-slot-signal.yml"))
        self.assertEqual(relay["permissions"], {})
        self.assertEqual(relay["on"]["pull_request"]["types"], ["closed", "labeled"])
        self.assertIn(relay["name"], workflow["on"]["workflow_run"]["workflows"])
        issue, comments = self.fixture()
        queue = [self.queue_item(9), self.queue_item(8), self.queue_item(7)]
        # Model two triggers taking the Actions lock in turn, before any PR appears.
        self.run_assignment(issue, comments, queue=queue, limit=2, passes=2, expected_order=[7])

    def test_reserves_last_slot_for_oldest_eligible_unblocker(self):
        issue, comments = self.fixture()
        queue = [self.queue_item(7), self.queue_item(8)]
        waiting = self.copilot_pull(body="Blocked by #8")
        self.run_assignment(issue, comments, queue=queue, pulls=[waiting], limit=2, expected_order=[8])
        labeled = issue | {"labels": issue["labels"] + [{"name": "factory:unblocker"}]}
        self.run_assignment(labeled, comments, queue=queue, pulls=[waiting], limit=2, expected_order=[7])
        self.run_assignment(labeled, [], queue=queue, pulls=[waiting], limit=2, expected_order=[])

    def test_overlap_clears_after_park_and_oldest_keeps_its_age(self):
        issue, comments = self.fixture()
        _, other_comments = self.fixture()
        comments[0]["body"] += "\nReview `workflow-invariants.rb`."
        queue = [self.queue_item(8), self.queue_item(7)]
        active = self.copilot_pull()
        files = {10: ["scripts/factory/workflow-invariants.rb"]}
        self.run_assignment(issue, comments, queue=queue, pulls=[active], files=files, expected_order=[])
        self.run_assignment(issue, comments, queue=queue, pulls=[active], files=files,
                            other_comments=other_comments, expected_order=[8])
        self.run_assignment(issue, comments, queue=queue, pulls=[active | {"labels": [{"name": "factory:parked"}]}],
                            files=files, limit=2, expected_order=[7])
        self.run_assignment(issue, comments, queue=queue, pulls=[active], files={10: ["README.md"]},
                            expected_order=[7])

    def test_counts_one_slot_per_assignment_and_releases_closed_pr(self):
        issue, comments = self.fixture()
        waiting = self.queue_item(6, "other", assignees=[{"id": 198982749}])
        queue = [waiting, self.queue_item(7)]
        linked = {"timelineItems": {"nodes": [{"createdAt": "2026-01-06T10:00:00Z",
                                                "assignee": {"login": "copilot-swe-agent"}}]}}
        active = self.copilot_pull(body="- Fixes #6")
        self.run_assignment(issue, comments, queue=queue, pulls=[active], linked=linked, expected_order=[7])
        linked["closedByPullRequestsReferences"] = {"nodes": [
            {"number": 10, "state": "CLOSED", "createdAt": "2026-01-10T00:00:00Z",
             "author": {"login": "copilot-swe-agent"}, "repository": {"nameWithOwner": "kivarsha/changelog"}}]}
        self.run_assignment(issue, comments, queue=queue, linked=linked, limit=2, expected_order=[7])
        linked["closedByPullRequestsReferences"]["nodes"][0]["createdAt"] = "2026-01-05T00:00:00Z"
        self.run_assignment(issue, comments, queue=queue, linked=linked, limit=2, expected_order=[])

    def test_parking_an_issue_does_not_cancel_a_pending_assignment(self):
        issue, comments = self.fixture()
        waiting = self.queue_item(6, "factory:parked", assignees=[{"id": 198982749}])
        self.run_assignment(issue, comments, queue=[waiting, self.queue_item(7)], limit=2, expected_order=[])

    def test_dependabot_major_uses_shared_gate_and_policy_model(self):
        issue, comments = self.fixture()
        queue = [self.queue_item(8, "factory:major-pending", pull_request={})]
        sha = "a" * 40
        major = self.queue_item(8, "factory:major-pending", state="open", draft=False,
                                user={"id": 49699333, "login": "dependabot[bot]"},
                                head={"sha": sha, "repo": {"full_name": "kivarsha/changelog"}},
                                base={"ref": "main"}, assignees=[])
        receipt = [{"body": f"<!-- factory-dependabot-major:v1:{sha} -->", "user": {"id": 41898282},
                    "created_at": "2026-01-09T00:00:00Z", "updated_at": "2026-01-09T00:00:00Z"}]
        kwargs = {"queue": queue, "pulls": [major], "files": {8: ["README.md"]}, "major": True}
        self.run_assignment(issue, receipt, **kwargs, expected_order=[8], expected_model="major-policy-model")
        self.run_assignment(issue, receipt, **kwargs, missing_model=True, expected_order=[])
        self.run_assignment(issue, comments, **kwargs, expected_order=[])
        self.run_assignment(issue, receipt, **(kwargs | {"pulls": [major | {"draft": True}]}), expected_order=[])
        self.run_assignment(issue, receipt, **(kwargs | {"pulls": [major, self.copilot_pull()]}),
                            limit=2, expected_order=[])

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
        self.assertFalse(self.run_assignment(issue, comments + [reply | {"body": "Example:\n/decide B\nNot approval."}]))
        self.assertFalse(self.run_assignment(issue, comments + [reply | {"updated_at": "2026-01-04T00:00:00Z"}]))
        issue["labels"] = [{"name": "plan:posted"}]
        self.assertFalse(self.run_assignment(issue, comments + [reply]))
        issue["labels"].append({"name": "decision:made"})
        self.assertFalse(self.run_assignment(issue, comments))
        self.assertTrue(self.run_assignment(issue, comments + [reply], expected_model="gpt-6.2-astra"))
        rejection = reply | {"body": " \t/reject\r\n\x1c"}
        self.assertFalse(self.run_assignment(issue, comments + [rejection]))
        self.assertFalse(self.run_assignment(issue, comments + [reply, rejection]))
        self.assertFalse(self.run_assignment(issue, comments + [reply], final_comments=comments))
        halted = issue | {"labels": issue["labels"] + [{"name": "factory:halt"}]}
        self.assertFalse(self.run_assignment(issue, comments + [reply], final_issue=halted))
        parked = issue | {"labels": issue["labels"] + [{"name": "factory:parked"}]}
        self.assertFalse(self.run_assignment(parked, comments + [reply]))
        routine_issue, routine_comments = self.fixture()
        self.assertTrue(self.run_assignment(routine_issue, routine_comments, final_issue=issue,
                                            final_comments=comments + [reply], expected_model="gpt-6.2-astra"))


if __name__ == "__main__":
    unittest.main()
