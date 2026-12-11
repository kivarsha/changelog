import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class AgentChecksTests(unittest.TestCase):
    def run_checks(self, failure=""):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "scripts").mkdir()
            workflows = root / ".github/workflows"
            workflows.mkdir(parents=True)
            shutil.copy(ROOT / "scripts/check.sh", root / "scripts/check.sh")
            lock = workflows / "factory-planner.lock.yml"
            lock.write_text("original\n")
            (workflows / "ci.yml").write_text("name: CI\n")
            tools = root / "bin"
            tools.mkdir()
            mock = tools / "mock"
            mock.write_text(
                "#!/bin/bash\n"
                "name=${0##*/}\n"
                "echo \"$name $*\" >> \"$LOG\"\n"
                "if [[ \"$FAILURE\" == \"$name\" ]]; then exit 1; fi\n"
                "case \"$name\" in\n"
                "  swiftc) echo '{\"paths\":{\"runtimeLibraryPaths\":[\"/usr/lib/swift/linux\"]}}' ;;\n"
                "  gh-aw) if [[ \"$FAILURE\" == drift ]]; then echo changed > .github/workflows/factory-planner.lock.yml; fi ;;\n"
                "  swiftlint) if [[ \"$*\" == *BoundaryCanary.swift* ]]; then echo core_framework_boundary; exit 1; fi ;;\n"
                "esac\n"
            )
            mock.chmod(0o755)
            for name in ("swiftc", "gitleaks", "actionlint", "zizmor", "gh-aw", "swift", "python3", "ruby", "swiftlint"):
                (tools / name).symlink_to(mock)
            env = os.environ | {"PATH": f"{tools}:{os.environ['PATH']}", "LOG": str(root / "log"),
                                "FAILURE": failure}
            result = subprocess.run(["bash", "scripts/check.sh"], cwd=root, env=env, capture_output=True, text=True)
            return result.returncode, (root / "log").read_text(), lock.read_text()

    def test_runs_required_checks(self):
        status, log, lock = self.run_checks()
        self.assertEqual(status, 0)
        for command in ("gitleaks git", "gitleaks dir", "actionlint", "zizmor", "gh-aw compile",
                        "swift build", "swift test", "swift format lint", "swiftlint lint --strict"):
            self.assertIn(command, log)
        self.assertEqual(lock, "original\n")

    def test_fails_fast_and_restores_lock_on_drift(self):
        status, log, _ = self.run_checks("gitleaks")
        self.assertNotEqual(status, 0)
        self.assertNotIn("swift test", log)
        status, log, lock = self.run_checks("drift")
        self.assertNotEqual(status, 0)
        self.assertNotIn("swift test", log)
        self.assertEqual(lock, "original\n")


if __name__ == "__main__":
    unittest.main()
