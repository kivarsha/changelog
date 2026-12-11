import json
import unittest

from scripts.factory.planner import InvalidPlan, admitted, parse_plan


def example():
    return {
        "architecture": "Keep the boundary simple.",
        "design": "Support keyboard navigation.",
        "security": "Avoid collecting personal data.",
        "test": "Exercise the error path.",
        "risk": "low",
        "decision_needed": False,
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
    def test_valid_routine_and_decision_plans(self):
        plan = parse_plan(json.dumps(example()))
        self.assertFalse(plan.decision_needed)
        decision = example()
        decision.update(decision_needed=True, options=["Option A", "Option B"], recommendation="Choose A")
        plan = parse_plan(json.dumps(decision))
        self.assertEqual(plan.options, ("Option A", "Option B"))
        self.assertTrue(plan.decision_needed)

    def test_rejects_missing_lens_and_ambiguous_decisions(self):
        cases = []
        missing = example()
        del missing["test"]
        cases.append(missing)
        for changes in (
            {"decision_needed": True},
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

    def test_rejects_duplicate_keys_and_large_or_malformed_output(self):
        for raw in ('{"risk":"low","risk":"high"}', "not json", "x" * 16385):
            with self.subTest(raw=raw[:30]), self.assertRaises(InvalidPlan):
                parse_plan(raw)


if __name__ == "__main__":
    unittest.main()
