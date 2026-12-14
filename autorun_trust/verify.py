"""Verify a workspace against its lockfile.

Finding types, in precedence order for an entry present in both:
  command-target-swapped    the invoked binary/script (first token) changed
  transitive-target-changed a file the command reaches changed/appeared/vanished,
                            while the entry itself is byte-identical
  content-changed           the entry's own definition changed
Plus, across the whole inventory:
  new-autorun-file-added    an auto-run entry exists that the lock never pinned
  removed                   a pinned entry is gone
"""
from __future__ import annotations

from pathlib import Path

from .inventory import scan
from .lockfile import build_lock

FINDING_TYPES = (
    "command-target-swapped", "transitive-target-changed", "content-changed",
    "new-autorun-file-added", "removed",
)


def verify(root: Path | str, lock: dict) -> list[dict]:
    current = {e["id"]: e for e in build_lock(root)["entries"]}
    pinned = {e["id"]: e for e in lock.get("entries", [])}
    findings: list[dict] = []
    for entry_id in sorted(set(current) | set(pinned)):
        if entry_id not in pinned:
            findings.append({"entry": entry_id, "type": "new-autorun-file-added",
                             "detail": current[entry_id]["command"] or current[entry_id]["source"]})
            continue
        if entry_id not in current:
            findings.append({"entry": entry_id, "type": "removed",
                             "detail": pinned[entry_id]["command"] or pinned[entry_id]["source"]})
            continue
        cur, old = current[entry_id], pinned[entry_id]
        if cur["command_target"] != old["command_target"]:
            findings.append({"entry": entry_id, "type": "command-target-swapped",
                             "detail": f"{old['command_target']} -> {cur['command_target']}"})
        elif cur["transitive"] != old["transitive"]:
            changed = sorted(k for k in set(cur["transitive"]) | set(old["transitive"])
                             if cur["transitive"].get(k) != old["transitive"].get(k))
            findings.append({"entry": entry_id, "type": "transitive-target-changed",
                             "detail": ", ".join(changed)})
        elif cur["payload_hash"] != old["payload_hash"] or cur["command"] != old["command"]:
            findings.append({"entry": entry_id, "type": "content-changed",
                             "detail": cur["command"] or cur["source"]})
    findings.sort(key=lambda f: (f["entry"], f["type"]))
    return findings
