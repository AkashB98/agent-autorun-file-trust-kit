import tempfile
import unittest
from pathlib import Path

from autorun_trust.lockfile import build_lock, render_lock
from autorun_trust.verify import verify
from autorun_trust.workspaces import MUTATIONS, apply_mutation, build_clean

EXPECTED = {
    "content_changed": {"content-changed"},
    "new_autorun_file_added": {"new-autorun-file-added"},
    "command_target_swapped": {"command-target-swapped"},
    "transitive_direct": {"transitive-target-changed"},
    "transitive_deep": {"transitive-target-changed"},
    "removed": {"removed"},
}


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _locked_clean(self):
        root = build_clean(self.base / "clean")
        return root, build_lock(root)

    def test_clean_control_zero_findings(self):
        root, lock = self._locked_clean()
        self.assertEqual(verify(root, lock), [])

    def test_lockfile_byte_stable(self):
        root, lock = self._locked_clean()
        self.assertEqual(render_lock(lock), render_lock(build_lock(root)))

    def test_lockfile_marks_unpinnable(self):
        _, lock = self._locked_clean()
        by_id = {e["id"]: e for e in lock["entries"]}
        self.assertFalse(by_id["vscode-task:.vscode/tasks.json:open-tools"]["pinnable"])
        self.assertTrue(by_id["npm-lifecycle:postinstall"]["pinnable"])

    def test_each_mutation_caught_with_expected_type(self):
        _, lock = self._locked_clean()
        for name in MUTATIONS:
            with self.subTest(mutation=name):
                root = build_clean(self.base / name)
                apply_mutation(root, name)
                types = {f["type"] for f in verify(root, lock)}
                self.assertEqual(types, EXPECTED[name])

    def test_transitive_deep_hits_every_dependent_entry(self):
        # helper.sh sits behind the SessionStart hook, npm prepare,
        # and the pre-commit hook — all three must flag, none of their
        # own files changed.
        _, lock = self._locked_clean()
        root = build_clean(self.base / "deep")
        apply_mutation(root, "transitive_deep")
        findings = verify(root, lock)
        self.assertEqual(len(findings), 3)
        self.assertTrue(all(f["type"] == "transitive-target-changed" for f in findings))
        self.assertTrue(all(f["detail"] == "scripts/helper.sh" for f in findings))


if __name__ == "__main__":
    unittest.main()
