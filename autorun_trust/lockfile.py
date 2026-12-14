"""Lockfile: the pinned inventory. Deterministic JSON — sorted keys,
fixed indent, no timestamps, no absolute paths — so a lockfile diff is
a reviewable diff."""
from __future__ import annotations

import json
from pathlib import Path

from .inventory import Entry, scan

LOCK_VERSION = 1


def build_lock(root: Path | str) -> dict:
    entries = scan(root)
    return {
        "version": LOCK_VERSION,
        "entry_count": len(entries),
        "entries": [e.to_dict() for e in entries],
    }


def render_lock(lock: dict) -> str:
    return json.dumps(lock, indent=2, sort_keys=True) + "\n"


def write_lock(root: Path | str, out_path: Path | str) -> dict:
    lock = build_lock(root)
    Path(out_path).write_text(render_lock(lock), encoding="utf-8")
    return lock


def load_lock(path: Path | str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
