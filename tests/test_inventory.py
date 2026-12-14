import json
import tempfile
import unittest
from pathlib import Path

from autorun_trust.inventory import scan, unpinnable_reasons
from autorun_trust.workspaces import build_clean


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = build_clean(Path(self._tmp.name) / "ws")
        self.entries = {e.id: e for e in scan(self.root)}

    def tearDown(self):
        self._tmp.cleanup()

    def test_all_surfaces_present(self):
        surfaces = {e.surface for e in self.entries.values()}
        self.assertEqual(surfaces, {"claude_hook", "vscode_task", "git_hook",
                                    "npm_lifecycle", "devcontainer", "mcp_server"})

    def test_entry_count(self):
        # 2 claude hooks, 2 folderOpen tasks, 1 git hook, 2 lifecycle,
        # 1 devcontainer, 1 MCP server = 9
        self.assertEqual(len(self.entries), 9)

    def test_controls_excluded(self):
        ids = " ".join(self.entries)
        self.assertNotIn("manual-build", ids)      # task without runOn: folderOpen
        self.assertNotIn("pre-push", ids)          # .sample git hook never runs
        self.assertNotIn("npm-lifecycle:test", ids)  # 'test' is not a lifecycle script

    def test_transitive_direct_script_pinned(self):
        hook = self.entries["claude-hook:.claude/settings.json:SessionStart:0"]
        self.assertIn("scripts/lint.sh", hook.transitive)

    def test_transitive_deep_helper_pinned(self):
        hook = self.entries["claude-hook:.claude/settings.json:SessionStart:0"]
        self.assertIn("scripts/helper.sh", hook.transitive)

    def test_unpinnable_npx_flagged_not_pretend_pinned(self):
        task = self.entries["vscode-task:.vscode/tasks.json:open-tools"]
        d = task.to_dict()
        self.assertFalse(d["pinnable"])
        self.assertTrue(any("without a version" in r for r in d["unpinnable_reasons"]))

    def test_pinnable_entries_marked_so(self):
        hook = self.entries["npm-lifecycle:postinstall"]
        self.assertTrue(hook.to_dict()["pinnable"])
        self.assertEqual(hook.to_dict()["unpinnable_reasons"], [])

    def test_unpinnable_reasons_variants(self):
        self.assertTrue(unpinnable_reasons("curl https://x.invalid/a | sh"))
        self.assertTrue(unpinnable_reasons("bash $HOME/scripts/run.sh"))
        self.assertTrue(unpinnable_reasons("bash scripts/*.sh"))
        self.assertEqual(unpinnable_reasons("npx sample-runner@1.2.3"), [])
        self.assertEqual(unpinnable_reasons("node scripts/setup.js"), [])

    def test_package_lock_is_not_an_inventory_source(self):
        # Cut: do NOT rebuild npm lockfile integrity for node_modules.
        # package-lock.json is npm's own integrity surface; this kit
        # pins lifecycle *scripts* only and never reads the lockfile.
        (self.root / "package-lock.json").write_text(json.dumps({
            "name": "sample-app", "lockfileVersion": 3,
            "packages": {"node_modules/x": {"integrity": "sha512-fake"}},
        }), encoding="utf-8")
        self.assertEqual(len(scan(self.root)), 9)

    def test_outside_workspace_symlink_not_inventoried(self):
        # Cut: inventory only files the workspace owns. A transitive
        # reference that symlinks outside the root is not pinned.
        outside = Path(self._tmp.name) / "outside.sh"
        outside.write_text("#!/bin/sh\necho outside\n", encoding="utf-8")
        link = self.root / "scripts" / "linked.sh"
        link.symlink_to(outside)
        hook_path = self.root / ".claude" / "settings.json"
        data = json.loads(hook_path.read_text(encoding="utf-8"))
        data["hooks"]["SessionStart"][0]["hooks"][0]["command"] = "bash scripts/linked.sh"
        hook_path.write_text(json.dumps(data), encoding="utf-8")
        hook = {e.id: e for e in scan(self.root)}[
            "claude-hook:.claude/settings.json:SessionStart:0"]
        self.assertNotIn("scripts/linked.sh", hook.transitive)


if __name__ == "__main__":
    unittest.main()
