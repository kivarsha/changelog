import importlib.util
import pathlib
import unittest


PATH = pathlib.Path(__file__).resolve().parents[1] / "scripts/factory/merger.py"
SPEC = importlib.util.spec_from_file_location("factory_merger", PATH)
merger = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(merger)


class TrustedChecksTests(unittest.TestCase):
    def setUp(self):
        self.head = "a" * 40
        self.apps = {
            "ci-core": 101,
            "ci-ios": 101,
            "factory/plan-scope": 103,
            "factory/privacy": 104,
        }
        self.runs = [
            {
                "name": name,
                "head_sha": self.head,
                "app": {"id": app_id},
                "status": "completed",
                "conclusion": "success",
            }
            for name, app_id in self.apps.items()
        ]

    def evaluate(self, **overrides):
        args = {
            "head_sha": self.head,
            "trusted_app_ids": self.apps,
            "check_runs": self.runs,
            "complete": True,
        }
        args.update(overrides)
        return merger.trusted_checks_pass(**args)

    def test_exact_successful_checks_from_distinct_apps_pass(self):
        self.assertTrue(self.evaluate())

    def test_missing_stale_incomplete_or_duplicate_check_fails(self):
        self.assertFalse(self.evaluate(complete=False))
        self.assertFalse(self.evaluate(check_runs=self.runs[:-1]))
        self.assertFalse(self.evaluate(head_sha="b" * 40))
        self.assertFalse(self.evaluate(check_runs=self.runs + [self.runs[0]]))

    def test_untrusted_or_unfinished_check_fails(self):
        for field, value in (
            ("app", {"id": 999}),
            ("status", "in_progress"),
            ("conclusion", "failure"),
        ):
            with self.subTest(field=field):
                runs = [dict(run) for run in self.runs]
                runs[0][field] = value
                self.assertFalse(self.evaluate(check_runs=runs))

    def test_ci_checks_share_an_app_and_other_roles_are_distinct(self):
        self.assertFalse(self.evaluate(trusted_app_ids={}))
        cross_role_reuse = (
            ("ci-core", "factory/plan-scope"),
            ("ci-ios", "factory/privacy"),
            ("factory/plan-scope", "factory/privacy"),
        )
        for first, second in cross_role_reuse:
            with self.subTest(first=first, second=second):
                app_ids = dict(self.apps)
                app_ids[second] = app_ids[first]
                self.assertFalse(self.evaluate(trusted_app_ids=app_ids))

        separate_ci_apps = dict(self.apps)
        separate_ci_apps["ci-ios"] = 102
        self.assertFalse(self.evaluate(trusted_app_ids=separate_ci_apps))

        boolean_id = dict(self.apps)
        boolean_id["ci-core"] = True
        self.assertFalse(self.evaluate(trusted_app_ids=boolean_id))

    def test_malformed_evidence_fails_closed(self):
        for runs in (None, [{}], [None]):
            with self.subTest(runs=runs):
                self.assertFalse(self.evaluate(check_runs=runs))
        self.assertFalse(self.evaluate(head_sha="not-a-commit"))


if __name__ == "__main__":
    unittest.main()
