import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/factory-auto-merge.yml"


class AutoMergeWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = subprocess.run(
            ["ruby", "-ryaml", "-rjson", "-e",
             'puts JSON.generate(YAML.safe_load(File.read(ARGV[0]))["jobs"]["enable"]["steps"][0]["run"])',
             str(WORKFLOW)], check=True, stdout=subprocess.PIPE, text=True,
        )
        cls.script = json.loads(source.stdout)

    def execute(self, pull, enabled=True):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pull.json").write_text(json.dumps(pull))
            gh = root / "gh"
            gh.write_text(
                "#!/bin/sh\n"
                "case \"$1 $2\" in\n"
                "  'pr view') echo \"$AUTO_ENABLED\" ;;\n"
                "  'pr merge') echo \"$*\" >> \"$FIXTURE_ROOT/calls\" ;;\n"
                "  'api '*) cat \"$FIXTURE_ROOT/pull.json\" ;;\n"
                "  *) exit 1 ;;\n"
                "esac\n"
            )
            gh.chmod(0o755)
            env = os.environ | {
                "PATH": f"{root}:{os.environ['PATH']}", "FIXTURE_ROOT": str(root),
                "GH_REPO": "kivarsha/changelog", "PR_NUMBER": "7", "EVENT_ACTION": "synchronize",
                "ALLOWED_AUTHORS": '["kivarsha"]', "AUTO_ENABLED": str(enabled).lower(),
            }
            result = subprocess.run(["bash", "-c", self.script], env=env, capture_output=True, text=True)
            calls = (root / "calls").read_text().splitlines() if (root / "calls").exists() else []
            return result.returncode, calls

    def test_synchronize_disables_then_reenables_only_for_eligible_pr(self):
        pull = {"state": "open", "base": {"ref": "main"}, "head": {"repo": {"full_name": "kivarsha/changelog"}},
                "draft": False, "labels": [], "user": {"login": "kivarsha", "type": "User", "id": 1}}
        status, calls = self.execute(pull)
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --disable-auto", "pr merge 7 --auto --merge"])
        status, calls = self.execute(pull | {"user": {"login": "outsider", "type": "User", "id": 2}})
        self.assertNotEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --disable-auto"])
        status, calls = self.execute(pull | {"labels": [{"name": "factory:halt"}]})
        self.assertNotEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --disable-auto"])

    def test_dependabot_requires_triage_ready_and_no_blocking_labels(self):
        pull = {
            "state": "open", "base": {"ref": "main"},
            "head": {"repo": {"full_name": "kivarsha/changelog"}},
            "draft": False, "labels": [{"name": "factory:dependabot-ready"}],
            "user": {"login": "dependabot[bot]", "type": "Bot", "id": 49699333},
        }
        status, calls = self.execute(pull)
        self.assertEqual(status, 0)
        self.assertEqual(calls, ["pr merge 7 --disable-auto", "pr merge 7 --auto --merge"])
        for label in ("factory:major-pending", "needs:decision", "factory:halt"):
            status, calls = self.execute(pull | {"labels": [{"name": label}]})
            self.assertEqual(status, 0)
            self.assertEqual(calls, ["pr merge 7 --disable-auto"])


if __name__ == "__main__":
    unittest.main()
