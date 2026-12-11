import json
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"


def load_workflow(path):
    result = subprocess.run(
        ["ruby", "-ryaml", "-rjson", "-e", "puts JSON.generate(YAML.safe_load_file(ARGV[0]))", str(path)],
        check=True, stdout=subprocess.PIPE, text=True,
    )
    return json.loads(result.stdout)


class AssignmentIsolationTests(unittest.TestCase):
    def test_assignment_secret_is_referenced_only_by_isolated_jobs(self):
        found = set()
        for path in WORKFLOWS.glob("*.yml"):
            workflow = load_workflow(path)
            self.assertNotIn("GH_AW_AGENT_TOKEN", json.dumps({k: v for k, v in workflow.items() if k != "jobs"}))
            for name, job in workflow["jobs"].items():
                if "GH_AW_AGENT_TOKEN" not in json.dumps(job):
                    continue
                found.add((path.name, name))
                self.assertEqual(job.get("environment"), "factory")
                self.assertEqual(job.get("permissions"), {})
                self.assertEqual(len(job.get("steps", [])), 1)
                step = job["steps"][0]
                self.assertNotIn("uses", step)
                self.assertNotIn("checkout", step["run"])
                self.assertNotIn("artifact", step["run"])
                self.assertNotIn("source ", step["run"])
                self.assertNotIn("GH_AW_AGENT_TOKEN", step["run"])
        self.assertEqual(found, {("factory-assign.yml", "assign"),
                                 ("factory-dependabot.yml", "assign_major"),
                                 ("factory-canary.yml", "hashes")})

    def test_live_planner_does_not_reference_assignment_secret(self):
        for name in ("factory-planner.md", "factory-planner.lock.yml"):
            self.assertNotIn("GH_AW_AGENT_TOKEN", (WORKFLOWS / name).read_text())
