import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from autorun_trust.cli import main
from autorun_trust.workspaces import build_clean


class CliTests(unittest.TestCase):
    def test_demo_and_check_pass(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(["demo"]), 0)
            self.assertEqual(main(["check"]), 0)
        out = buf.getvalue()
        self.assertIn("transitive-target-changed", out)
        self.assertIn("check ok", out)

    def test_scan_lock_verify_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = build_clean(Path(tmp) / "ws")
            lock_path = Path(tmp) / "autorun.lock.json"
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["lock", str(root), "--out", str(lock_path)]), 0)
                self.assertEqual(main(["verify", str(root), "--lock", str(lock_path)]), 0)
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(main(["scan", str(root)]), 0)
            self.assertEqual(len(json.loads(buf.getvalue())), 9)


if __name__ == "__main__":
    unittest.main()
