import importlib.util
import pathlib
import unittest


PATH = pathlib.Path(__file__).resolve().parents[1] / "scripts/factory/privacy.py"
SPEC = importlib.util.spec_from_file_location("factory_privacy", PATH)
privacy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(privacy)


class PrivacyTests(unittest.TestCase):
    def test_untrusted_authors_are_ignored_without_reading_content_or_secret(self):
        def unexpected():
            self.fail("untrusted content must not be evaluated")

        self.assertEqual(
            privacy.check_authorized("stranger", ["trusted"], unexpected, unexpected),
            "ignored",
        )

    def test_all_matches_have_the_same_generic_result(self):
        for value in ("example@example.test.", "212-555-0101", "2125550101", "PRIVATEWORD"):
            with self.subTest(value=value):
                self.assertEqual(
                    privacy.check_authorized("TRUSTED", ["trusted"], lambda: value, lambda: "privateword"),
                    "privacy check failed",
                )

    def test_unicode_normalization_and_nonmatches(self):
        self.assertEqual(
            privacy.check_authorized("trusted", ["trusted"], lambda: "ＦＯＯ", lambda: "foo"),
            "privacy check failed",
        )
        self.assertEqual(
            privacy.check_authorized("trusted", ["trusted"], lambda: "routine update", lambda: "privateword"),
            "passed",
        )

    def test_missing_denylist_fails_closed(self):
        with self.assertRaises(ValueError):
            privacy.check_authorized("trusted", ["trusted"], lambda: "safe", lambda: "\n")


if __name__ == "__main__":
    unittest.main()
