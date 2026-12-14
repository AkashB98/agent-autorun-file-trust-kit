"""Demo: lock a clean synthetic workspace, show it verifies clean,
then plant a transitive change (the hook file never changes) and show
the re-scan catching it."""
from __future__ import annotations

import tempfile
from pathlib import Path

from .lockfile import build_lock
from .verify import verify
from .workspaces import apply_mutation, build_clean


def run_demo() -> list[str]:
    lines: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        root = build_clean(Path(tmp) / "sample-app")
        lock = build_lock(root)
        lines.append(f"locked {lock['entry_count']} auto-run entries in the clean workspace")
        clean = verify(root, lock)
        lines.append(f"verify clean workspace: {len(clean)} findings")
        assert clean == [], clean
        apply_mutation(root, "transitive_deep")
        hits = verify(root, lock)
        for hit in hits:
            lines.append(f"caught: {hit['type']} on {hit['entry']} ({hit['detail']})")
        assert hits and all(h["type"] == "transitive-target-changed" for h in hits), hits
        lines.append("the hook files never changed — the helper one hop behind them did, "
                     "and transitive pinning caught it")
    return lines
