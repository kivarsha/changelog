import importlib.util
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/factory"))
SPEC = importlib.util.spec_from_file_location("auto_merge_scope", ROOT / "scripts/factory/auto_merge_scope.py")
scope = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(scope)


class AutoMergeScopeTests(unittest.TestCase):
    def test_routine_changes_can_proceed(self):
        self.assertTrue(scope.eligible([[{"filename": "App/Example.swift", "status": "modified"}]], 1))

    def test_control_plane_and_renamed_source_are_blocked(self):
        for item in (
            {"filename": ".github/workflows/ci.yml", "status": "modified"},
            {"filename": "App/Example.swift", "previous_filename": "scripts/factory/grant.py", "status": "renamed"},
        ):
            with self.subTest(item=item):
                self.assertFalse(scope.eligible([[item]], 1))

    def test_incomplete_or_unexpected_responses_are_blocked(self):
        item = {"filename": "App/Example.swift", "status": "modified"}
        self.assertFalse(scope.eligible([[item]], 2))
        self.assertFalse(scope.eligible([[item]], 3000))
        self.assertFalse(scope.eligible([[{"filename": "App/X.swift", "status": "renamed"}]], 1))
        self.assertFalse(scope.eligible([[{"filename": "App/X.swift", "status": "unknown"}]], 1))


if __name__ == "__main__":
    unittest.main()
