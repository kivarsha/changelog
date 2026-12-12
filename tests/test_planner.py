import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.factory.planner import InvalidPlan, admitted, form_requires_decision, parse_comment, parse_plan
from scripts.factory.planner_followup import decision_brief, published_plan


def example():
    return {
        "architecture": "Keep the boundary simple.",
        "design": "Support keyboard navigation.",
        "security": "Avoid collecting personal data.",
        "test": "Exercise the error path.",
        "risk": "low",
        "decision_needed": False,
        "question": "",
        "options": [],
        "recommendation": "",
    }


class AdmissionTests(unittest.TestCase):
    def test_both_identities_must_be_explicitly_allowed(self):
        allowed = frozenset({"kivarsha", "trusted-collaborator"})
        self.assertTrue(admitted("KIVARSHA", "trusted-collaborator", allowed))
        self.assertFalse(admitted("outsider", "kivarsha", allowed))
        self.assertFalse(admitted("kivarsha", "outsider", allowed))
        self.assertFalse(admitted("kivarsha", "kivarsha", frozenset()))
        self.assertFalse(admitted("kivarsha", "kivarsha", frozenset({"kivarsha", ""})))


class PlanTests(unittest.TestCase):
    def test_form_sensitive_options_force_a_decision(self):
        form = ("### Problem\nx\n### Desired outcome\nx\n### Acceptance criteria\nx\n"
                "### Sensitive areas\n- [ ] Data or privacy\n- [ ] Money or billing\n"
                "- [ ] Authentication or authorization\n")
        self.assertFalse(form_requires_decision(form))
        self.assertTrue(form_requires_decision(form.replace("[ ] Data", "[x] Data")))
        with self.assertRaises(InvalidPlan):
            form_requires_decision(form.replace("### Sensitive areas", "### Other"))

    def test_valid_routine_and_decision_plans(self):
        plan = parse_plan(json.dumps(example()))
        self.assertFalse(plan.decision_needed)
        decision = example()
        decision.update(decision_needed=True, question="Which option?", options=["Option A", "Option B"], recommendation="Choose A")
        plan = parse_plan(json.dumps(decision))
        self.assertEqual(plan.options, ("Option A", "Option B"))
        self.assertTrue(plan.decision_needed)
        brief = decision_brief(plan, 42)
        self.assertEqual(brief.splitlines()[0], "Which option?")
        self.assertIn("🚀 A. Option A", brief)
        self.assertIn("🎉 B. Option B", brief)
        self.assertIn("👍 Recommendation: Choose A @kivarsha", brief)
        self.assertIn("React to answer. Comment if you need more.", brief)
        self.assertLessEqual(len(brief.split()), 60)

    def test_rejects_missing_lens_and_ambiguous_decisions(self):
        cases = []
        missing = example()
        del missing["test"]
        cases.append(missing)
        for changes in (
            {"decision_needed": True},
            {"risk": "high"},
            {"decision_needed": True, "question": "Which?", "options": ["@all"], "recommendation": "A"},
            {"decision_needed": False, "options": ["Option A"]},
            {"decision_needed": True, "options": ["A", "B", "C", "D"], "recommendation": "A"},
            {"decision_needed": True, "options": ["word " * 60], "recommendation": "A"},
            {"decision_needed": 1},
            {"risk": []},
        ):
            item = example()
            item.update(changes)
            cases.append(item)
        for item in cases:
            with self.subTest(item=item), self.assertRaises(InvalidPlan):
                parse_plan(json.dumps(item))

    def test_prompt_word_limit_fits_the_published_brief(self):
        data = example()
        data.update(decision_needed=True, question="word " * 31 + "question?",
                    options=["One", "Two", "Three"], recommendation="One")
        brief = decision_brief(parse_plan(json.dumps(data)), 42)
        self.assertLessEqual(len(brief.split()), 60)

    def test_failed_plan_cleanup_only_removes_the_expected_bot_comment(self):
        source = subprocess.run(
            ["ruby", "-ryaml", "-rjson", "-e",
             'doc = File.read(ARGV[0]).split("---", 3)[1]; '
             'puts JSON.generate(YAML.safe_load(doc)["jobs"]["route"]["steps"][2]["run"])',
             str(Path(__file__).resolve().parents[1] / ".github/workflows/factory-planner.md")],
            check=True, stdout=subprocess.PIPE, text=True,
        )
        script = json.loads(source.stdout)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mock = root / "gh"
            mock.write_text('#!/bin/sh\ncase "$*" in *DELETE*) touch "$FIXTURE_ROOT/deleted" ;; '
                            '*) cat "$FIXTURE_ROOT/comment.json" ;; esac\n')
            mock.chmod(0o755)
            env = os.environ | {"PATH": f"{root}:{os.environ['PATH']}", "FIXTURE_ROOT": str(root),
                                "GH_REPO": "kivarsha/changelog", "ISSUE_NUMBER": "7", "COMMENT_ID": "42"}
            comment = {"user": {"id": 41898282}, "body": "Factory plan (v1)",
                       "issue_url": "https://api.github.com/repos/kivarsha/changelog/issues/7",
                       "created_at": "time", "updated_at": "time"}
            (root / "comment.json").write_text(json.dumps(comment))
            self.assertEqual(subprocess.run(["bash", "-e", "-c", script], env=env, capture_output=True).returncode, 0)
            self.assertTrue((root / "deleted").exists())
            (root / "deleted").unlink()
            comment["user"]["id"] = 1
            (root / "comment.json").write_text(json.dumps(comment))
            self.assertNotEqual(subprocess.run(["bash", "-e", "-c", script], env=env, capture_output=True).returncode, 0)
            self.assertFalse((root / "deleted").exists())

    def test_existing_decision_prevents_replanning(self):
        source = subprocess.run(
            ["ruby", "-ryaml", "-rjson", "-e",
             'doc = File.read(ARGV[0]).split("---", 3)[1]; '
             'puts JSON.generate(YAML.safe_load(doc)["jobs"]["deduplicate"]["steps"][0]["run"])',
             str(Path(__file__).resolve().parents[1] / ".github/workflows/factory-planner.md")],
            check=True, stdout=subprocess.PIPE, text=True,
        )
        script = json.loads(source.stdout)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mock = root / "gh"
            mock.write_text('#!/bin/sh\ncat "$FIXTURE_ROOT/comments.json"\n')
            mock.chmod(0o755)
            env = os.environ | {"PATH": f"{root}:{os.environ['PATH']}", "FIXTURE_ROOT": str(root),
                                "GH_REPO": "kivarsha/changelog", "ISSUE_NUMBER": "7"}
            comments = root / "comments.json"
            comments.write_text("[[]]")
            self.assertEqual(subprocess.run(["bash", "-e", "-o", "pipefail", "-c", script],
                                            env=env, capture_output=True).returncode, 0)
            comments.write_text(json.dumps([[{"user": {"id": 41898282},
                                              "body": "<!-- factory-decision:v2:42 -->"}]]))
            self.assertNotEqual(subprocess.run(["bash", "-e", "-o", "pipefail", "-c", script],
                                               env=env, capture_output=True).returncode, 0)

    def test_rejects_duplicate_keys_and_large_or_malformed_output(self):
        for raw in ('{"risk":"low","risk":"high"}', "not json", "x" * 16385):
            with self.subTest(raw=raw[:30]), self.assertRaises(InvalidPlan):
                parse_plan(raw)

    def test_published_plan_requires_one_marker_and_one_json_block(self):
        body = (
            "Factory plan (v1)\n"
            "- [ ] Architecture/simplicity: review\n"
            "- [ ] Design/accessibility: review\n"
            "- [ ] Security/privacy: review\n"
            "- [ ] Test: review\n"
            "```json\n" + json.dumps(example()) + "\n```"
        )
        self.assertFalse(parse_comment(body).decision_needed)
        for invalid in (body.replace("Factory plan (v1)", "other"), body + body):
            with self.subTest(invalid=invalid), self.assertRaises(InvalidPlan):
                parse_comment(invalid)

        comment = {
            "body": body, "user": {"id": 41898282}, "created_at": "time", "updated_at": "time",
            "issue_url": "https://api.github.com/repos/kivarsha/changelog/issues/1",
        }
        self.assertFalse(published_plan(comment, 1).decision_needed)
        for invalid in (
            comment | {"user": {"id": 1}},
            comment | {"updated_at": "later"},
            comment | {"issue_url": "https://api.github.com/repos/kivarsha/changelog/issues/2"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(InvalidPlan):
                published_plan(invalid, 1)


if __name__ == "__main__":
    unittest.main()
