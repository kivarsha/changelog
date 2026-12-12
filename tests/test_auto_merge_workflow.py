import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/factory-auto-merge.yml"
SHA = "a" * 40
LINKED_ISSUE = {"number": 9, "repository": {"owner": {"login": "kivarsha"}, "name": "changelog"}}
CLOSE_BLOCKED = (
    "pr close 7 --repo kivarsha/changelog --comment Closing this draft because Copilot marked the work blocked."
)
BLOCKED_NOTICE = "Copilot reported blocked work in #7. The issue stays open for manual review."


class AutoMergeWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = subprocess.run(
            ["ruby", "-ryaml", "-rjson", "-e",
             'puts JSON.generate(YAML.safe_load(File.read(ARGV[0]))["jobs"]["enable"]["steps"][0]["run"])',
             str(WORKFLOW)], check=True, stdout=subprocess.PIPE, text=True,
        )
        cls.script = json.loads(source.stdout)

    def execute(
        self, pull, *, run_sha=SHA, conclusion="success", event_name="workflow_run",
        event_pull_requests=None, associated_prs=None, failed_merge_state=None,
        linked_issues=None, issue=None, issue_comments=(), parked_label_exists=True,
    ):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pull.json").write_text(json.dumps(pull))
            (root / "after.json").write_text(json.dumps(failed_merge_state or pull))
            (root / "associated.json").write_text(json.dumps(associated_prs or [{"number": 7}]))
            (root / "links.json").write_text(json.dumps({"closingIssuesReferences": linked_issues or []}))
            (root / "issue.json").write_text(json.dumps(issue or {"state": "open", "labels": []}))
            (root / "issue-comments.json").write_text(json.dumps([issue_comments]))
            event = {}
            if event_name == "workflow_run":
                event["workflow_run"] = {
                    "pull_requests": event_pull_requests if event_pull_requests is not None else [{"number": 7}],
                    "head_sha": run_sha,
                    "conclusion": conclusion,
                }
            (root / "event.json").write_text(json.dumps(event))
            gh = root / "gh"
            gh.write_text(
                "#!/bin/sh\n"
                "case \"$1\" in\n"
                "  api)\n"
                "    case \"$*\" in\n"
                "      *\"--method POST\"*) printf '%s\\n' \"$*\" >> \"$FIXTURE_ROOT/calls\" ;;\n"
                "      *\"/issues/9/comments?\"*) cat \"$FIXTURE_ROOT/issue-comments.json\" ;;\n"
                "      *\"/issues/9\") cat \"$FIXTURE_ROOT/issue.json\" ;;\n"
                "      *\"/labels/factory%3Aparked\"*) [ \"$PARKED_LABEL_EXISTS\" = true ] ;;\n"
                "      *\"commits/\"*\"/pulls\"*) jq -r '.[].number' \"$FIXTURE_ROOT/associated.json\" ;;\n"
                "      *\"pulls?state=open\"*) printf '7\\n' ;;\n"
                "      *\"pulls/7\"*) if [ -f \"$FIXTURE_ROOT/failed\" ]; then cat \"$FIXTURE_ROOT/after.json\"; else cat \"$FIXTURE_ROOT/pull.json\"; fi ;;\n"
                "      *) echo \"unmatched API: $*\" >&2; exit 1 ;;\n"
                "    esac ;;\n"
                "  label) printf '%s\\n' \"$*\" >> \"$FIXTURE_ROOT/calls\" ;;\n"
                "  pr) shift; if [ \"$1\" = view ]; then cat \"$FIXTURE_ROOT/links.json\"; exit 0; fi; "
                "printf 'pr %s\\n' \"$*\" >> \"$FIXTURE_ROOT/calls\"; "
                "if [ \"$FAIL_MERGE\" = true ]; then touch \"$FIXTURE_ROOT/failed\"; exit 1; fi ;;\n"
                "  *) exit 1 ;;\n"
                "esac\n"
            )
            gh.chmod(0o755)
            env = os.environ | {
                "PATH": f"{root}:{os.environ['PATH']}", "FIXTURE_ROOT": str(root),
                "GITHUB_EVENT_PATH": str(root / "event.json"),
                "GH_REPO": "kivarsha/changelog", "EVENT_NAME": event_name,
                "RUN_SHA": run_sha, "RUN_CONCLUSION": conclusion,
                "ALLOWED_AUTHORS": '["kivarsha"]',
                "FAIL_MERGE": str(failed_merge_state is not None).lower(),
                "PARKED_LABEL_EXISTS": str(parked_label_exists).lower(),
            }
            result = subprocess.run(["bash", "-c", self.script], env=env, capture_output=True, text=True)
            calls = (root / "calls").read_text().splitlines() if (root / "calls").exists() else []
            return result.returncode, calls

    def eligible_pull(self, **overrides):
        pull = {
            "state": "open", "base": {"ref": "main"}, "head": {
                "sha": SHA, "repo": {"full_name": "kivarsha/changelog"},
            },
            "draft": False, "labels": [],
            "user": {"login": "kivarsha", "type": "User", "id": 1},
            "auto_merge": None,
        }
        pull.update(overrides)
        return pull

    def test_auto_merge_is_enabled_only_for_ci_on_current_head(self):
        status, calls = self.execute(self.eligible_pull())
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --auto --merge"])

        status, calls = self.execute(self.eligible_pull(), run_sha="b" * 40)
        self.assertEqual(status, 0)
        self.assertEqual(calls, [])

    def test_falls_back_to_live_pull_requests_by_head_sha(self):
        status, calls = self.execute(self.eligible_pull(), event_pull_requests=[])
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --auto --merge"])

    def test_schedule_sweeps_open_pull_requests(self):
        for event in ("schedule", "workflow_dispatch"):
            status, calls = self.execute(self.eligible_pull(), event_name=event)
            self.assertEqual(status, 0)
            self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --auto --merge"])

    def test_failed_ci_does_not_enable_auto_merge(self):
        status, calls = self.execute(self.eligible_pull(), conclusion="failure")
        self.assertEqual(status, 0)
        self.assertEqual(calls, [])

    def test_current_head_revalidates_existing_auto_merge_after_ci(self):
        pull = self.eligible_pull(auto_merge={"enabled_at": "2026-01-01T00:00:00Z"})
        status, calls = self.execute(pull)
        self.assertEqual(status, 0)
        self.assertEqual(calls, [
            "pr merge 7 --repo kivarsha/changelog --disable-auto",
            "pr merge 7 --repo kivarsha/changelog --auto --merge",
        ])

        status, calls = self.execute(pull, conclusion="failure")
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --disable-auto"])

    def test_halt_disables_existing_auto_merge(self):
        status, calls = self.execute(self.eligible_pull(
            labels=[{"name": "factory:halt"}],
            auto_merge={"enabled_at": "2026-01-01T00:00:00Z"},
        ))
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --disable-auto"])

    def test_merge_race_only_ignores_failures_when_pull_is_closed(self):
        pull = self.eligible_pull(auto_merge={"enabled_at": "2026-01-01T00:00:00Z"})
        status, calls = self.execute(pull, failed_merge_state=pull | {"state": "closed"})
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --disable-auto"])

        status, calls = self.execute(pull, failed_merge_state=pull)
        self.assertNotEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --repo kivarsha/changelog --disable-auto"])

    def test_uses_trusted_events_without_pull_request_target_or_checkout(self):
        source = WORKFLOW.read_text()
        self.assertNotIn("pull_request_target:", source)
        self.assertIn("workflow_run:", source)
        self.assertIn("schedule:", source)
        self.assertNotIn("actions/checkout", source)

    def test_blocked_copilot_draft_parks_linked_issue_and_closes_even_on_red_ci(self):
        pull = self.eligible_pull(draft=True, title="Blocked: missing decision", assignees=[{"id": 198982749}])
        status, calls = self.execute(
            pull, conclusion="failure", linked_issues=[LINKED_ISSUE], parked_label_exists=False,
        )
        self.assertEqual(status, 0)
        self.assertEqual(calls, [
            "label create factory:parked --repo kivarsha/changelog",
            "api --method POST repos/kivarsha/changelog/issues/9/labels -f labels[]=factory:parked --silent",
            f"api --method POST repos/kivarsha/changelog/issues/9/comments -f body={BLOCKED_NOTICE} --silent",
            CLOSE_BLOCKED,
        ])

    def test_normal_draft_and_marked_non_copilot_draft_are_not_closed(self):
        pull = self.eligible_pull(draft=True, assignees=[{"id": 198982749}])
        self.assertEqual(self.execute(pull | {"title": "Handle blocked work"}), (0, []))
        self.assertEqual(self.execute(pull | {"title": "Blocked: normal draft", "assignees": []}), (0, []))
        self.assertEqual(self.execute(pull | {
            "title": "Blocked: fork draft", "head": pull["head"] | {"repo": {"full_name": "fork/changelog"}},
        }), (0, []))

    def test_blocked_draft_without_a_local_link_closes_without_touching_issues(self):
        pull = self.eligible_pull(draft=True, title="Blocked: dependency", user={"id": 198982749, "type": "Bot"})
        link = {"number": 9, "repository": {"owner": {"login": "another-repo"}, "name": "changelog"}}
        self.assertEqual(self.execute(pull, linked_issues=[link], event_name="schedule"), (0, [CLOSE_BLOCKED]))

    def test_blocked_draft_retry_does_not_repeat_existing_issue_updates(self):
        pull = self.eligible_pull(draft=True, title="Blocked: dependency", user={"id": 198982749, "type": "Bot"})
        issue = {"state": "open", "labels": [{"name": "factory:parked"}]}
        comments = [{"user": {"id": 41898282}, "body": BLOCKED_NOTICE}]
        self.assertEqual(self.execute(
            pull, linked_issues=[LINKED_ISSUE], issue=issue, issue_comments=comments,
        ), (0, [CLOSE_BLOCKED]))

    def test_blocked_draft_respects_factory_halt(self):
        pull = self.eligible_pull(
            draft=True, title="Blocked: dependency", user={"id": 198982749, "type": "Bot"},
            labels=[{"name": "factory:halt"}],
        )
        self.assertEqual(self.execute(pull, linked_issues=[LINKED_ISSUE]), (0, []))

    def test_blocked_ready_copilot_pr_disables_auto_merge_without_closing(self):
        pull = self.eligible_pull(
            title="Blocked: missing decision", assignees=[{"id": 198982749}], auto_merge={"enabled_at": "2026-01-01"},
        )
        self.assertEqual(self.execute(pull, event_name="schedule"), (0, [
            "pr merge 7 --repo kivarsha/changelog --disable-auto",
        ]))


if __name__ == "__main__":
    unittest.main()
