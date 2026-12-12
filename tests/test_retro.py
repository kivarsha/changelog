from datetime import date, datetime, timezone
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from scripts.factory import retro


NOW = datetime(2027, 1, 4, 3, 37, tzinfo=timezone.utc)
SUNDAY = date(2027, 1, 3)
ROW = dict.fromkeys(retro.KEYS, 4)
DAYS = {str(SUNDAY - i * retro.DAY): ROW for i in range(7)}


def issue(number, state="open", created="2027-01-03T00:00:00Z"):
    return {"number": number, "state": state, "created_at": created, "title": "Synthetic",
            "body": "", "labels": [{"name": retro.LABEL}], "user": {"id": retro.BOT_ID}}


class RetroTests(unittest.TestCase):
    def test_quota_includes_closed_and_unlabeled_recent_proposals(self):
        closed = issue(1, "closed")
        closed.update(labels=[], body=retro.PROPOSAL + "earlier -->")
        for opened, recent, expected in (([], [closed] * 3, 0), ([issue(1)] * 3, [], 0),
                                          ([], [closed] * 2, 1), ([], [], 3)):
            with self.subTest(expected=expected), patch.object(retro, "api", side_effect=[
                opened, recent, [{"name": retro.LABEL}]
            ]), patch.object(retro, "write_json", return_value='{"number":9}') as write:
                retro.publish_proposals("sample/repo", DAYS, SUNDAY, NOW)
                self.assertEqual(write.call_count, expected)
                for call in write.call_args_list:
                    self.assertEqual(call.args[:2], ("repos/sample/repo/issues", "POST"))
                    self.assertEqual(call.args[2]["labels"], [retro.LABEL])
                    body = call.args[2]["body"]
                    form = body.split("](https://", 1)[1].split(")", 1)[0]
                    query = parse_qs(urlsplit("https://" + form).query)
                    self.assertEqual(query["template"], ["idea.yml"])
                    self.assertIn("Target:", query["acceptance"][0])
                    self.assertNotIn("needs:decision", call.args)

    def test_quota_lookup_failure_never_files(self):
        with patch.object(retro, "api", side_effect=[[], RuntimeError()]), patch.object(retro, "write_json") as write:
            with self.assertRaises(RuntimeError):
                retro.publish_proposals("sample/repo", DAYS, SUNDAY, NOW)
            write.assert_not_called()

    def test_no_proposals_from_unknown_or_one_off_observations(self):
        days = {key: dict.fromkeys(retro.KEYS) for key in DAYS}
        days[str(SUNDAY)] = ROW
        self.assertEqual(list(retro.recommendations(days)), [])

    def test_monday_retry_reuses_ledger_proposals_and_digest(self):
        comments, issues = [], []
        number = 42
        repo = "sample/repo"
        marker, _, _ = retro.ledger([], SUNDAY)
        body = marker + "\n" + json.dumps(DAYS) + "\n-->"
        comments.append({"id": 1, "body": body, "user": {"id": retro.BOT_ID}})
        comments.append({"id": 2, "body": marker + "\ninvalid", "user": {"id": 7}})

        def api(path, **kwargs):
            if path.endswith("/issues/42"):
                return issue(number)
            if "/comments?" in path:
                return comments.copy()
            if "/labels?" in path:
                return [{"name": retro.LABEL}]
            self.assertIn("/issues?state=", path)
            return issues.copy()

        def write(path, method, data):
            if path.endswith("/issues"):
                item = issue(len(issues) + 10, created=NOW.isoformat())
                item.update(title=data["title"], body=data["body"])
                issues.append(item)
                return json.dumps(item)
            if method == "PATCH":
                comments[0]["body"] = data["body"]
            else:
                comments.append({"id": 3, "user": {"id": retro.BOT_ID}, "body": data["body"]})

        with patch.dict("os.environ", GH_REPO=repo, FACTORY_CONTROLS_ISSUE=str(number),
                        ASSIGNMENT_EXPIRY="2027-01-11", WEEKLY_RETRO="true"), \
                patch.object(retro, "datetime", wraps=datetime) as clock, \
                patch.object(retro, "collect", side_effect=[ROW, dict.fromkeys(ROW)]), \
                patch.object(retro.queue_metrics, "collect", return_value={"rechecks_per_merge": None}) as queue, \
                patch.object(retro, "guardrail_reviews", return_value=None), patch.object(retro, "api", side_effect=api), \
                patch.object(retro, "write_json", side_effect=write) as writes:
            clock.now.return_value = NOW
            retro.main()
            writes.reset_mock()
            retro.main()
            writes.assert_not_called()
            queue.assert_called_with(repo, datetime(2026, 12, 28, tzinfo=timezone.utc),
                                     datetime(2027, 1, 4, tzinfo=timezone.utc))
        self.assertEqual(len(comments), 3)
        self.assertEqual(len(issues), 3)
        self.assertIn("2026-W53", comments[-1]["body"])
        self.assertIn("2027-01-11", comments[-1]["body"])
        self.assertIn('<!-- factory-queue:v1 {"rechecks_per_merge": null} -->', comments[-1]["body"])
        self.assertIn("is%3Aopen+label%3Aneeds%3Adecision", comments[-1]["body"])
        self.assertIn("/pulls?q=is%3Aopen+label%3Aneeds%3Adecision", comments[-1]["body"])
        self.assertIn("- [ ] Check agent docs for `caveman` full style.", comments[-1]["body"])
        self.assertIn("docs and README with merged code and workflows", comments[-1]["body"])
        self.assertIn("Built / In progress / Next list against merged work and open issues", comments[-1]["body"])
        self.assertIn("batch any updates in one PR. Use `humanizer`.", comments[-1]["body"])
        self.assertNotIn("red_rounds", comments[-1]["body"])

    def test_invalid_expiry_never_echoed(self):
        with self.assertRaises(ValueError) as err:
            retro.expiry_date("synthetic-non-date")
        self.assertNotIn("synthetic", str(err.exception))
        self.assertIn("Replace the token privately", retro.digest("sample/repo", [], SUNDAY, NOW.date()))

    def test_halt_prevents_collection_and_writes(self):
        controls = issue(42)
        controls["labels"] = [{"name": "factory:halt"}]
        with patch.dict("os.environ", GH_REPO="sample/repo", FACTORY_CONTROLS_ISSUE="42"), \
                patch.object(retro, "api", return_value=controls), patch.object(retro, "collect") as collect, \
                patch.object(retro, "run") as write:
            retro.main()
            collect.assert_not_called()
            write.assert_not_called()

    def test_ledger_rejects_text_in_numeric_record(self):
        marker, _, _ = retro.ledger([], SUNDAY)
        record = {str(SUNDAY): ROW | {"red_rounds": "synthetic text"}}
        comment = {"user": {"id": retro.BOT_ID}, "body": marker + "\n" + json.dumps(record) + "\n-->"}
        with self.assertRaises(ValueError):
            retro.ledger([comment], SUNDAY)

    def test_guardrail_link_requires_current_bot_report(self):
        report = issue(7) | {"body": "<!-- factory-guardrail:weekly:v1:2026-12-28 -->\nSynthetic"}
        others = [report | {"user": {"id": 7}}, report | {"pull_request": {}},
                  report | {"body": report["body"].replace("12-28", "12-21")}]
        with patch.object(retro, "api", side_effect=[others, others + [report]]):
            self.assertIsNone(retro.guardrail_reviews("sample/repo", SUNDAY))
            self.assertEqual(retro.guardrail_reviews("sample/repo", SUNDAY), "Review the weekly guardrail report: #7.")


if __name__ == "__main__":
    unittest.main()
