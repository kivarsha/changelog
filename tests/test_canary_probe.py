import hashlib
import tempfile
import unittest
from pathlib import Path

from scripts.factory import canary_probe


class CanaryProbeTests(unittest.TestCase):
    def test_detects_canary_inside_a_file(self):
        canary = b"FACTORY_CANARY_" + b"a" * 64
        digest = hashlib.sha256(canary).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "fixture").write_bytes(b"prefix=" + canary + b"\n")
            with self.assertRaises(ValueError):
                canary_probe.scan([Path(directory)], {digest})
            canary_probe.scan([Path(directory)], {"0" * 64})

    def test_rejects_files_over_the_scan_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory, "large")
            with file.open("wb") as stream:
                stream.truncate(canary_probe._MAX_FILE + 1)
            with self.assertRaises(ValueError):
                canary_probe.scan([Path(directory)], {"0" * 64})


if __name__ == "__main__":
    unittest.main()
