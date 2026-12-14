"""CLI: scan | lock | verify | demo | check."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .demo import run_demo
from .inventory import scan
from .lockfile import build_lock, load_lock, render_lock, write_lock
from .verify import verify
from .workspaces import MUTATIONS, apply_mutation, build_clean


def _check() -> int:
    """Fixture check: clean workspace is silent, every planted mutation is caught."""
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        clean_root = build_clean(base / "clean")
        lock = build_lock(clean_root)
        if verify(clean_root, lock):
            failures.append("clean workspace produced findings")
        for name in MUTATIONS:
            root = build_clean(base / name)
            apply_mutation(root, name)
            if not verify(root, lock):
                failures.append(f"mutation {name} was NOT caught")
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1
    print(f"check ok: clean workspace silent, {len(MUTATIONS)} planted mutations all caught")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autorun-trust")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scan"); p.add_argument("workspace")
    p = sub.add_parser("lock"); p.add_argument("workspace"); p.add_argument("--out", required=True)
    p = sub.add_parser("verify"); p.add_argument("workspace"); p.add_argument("--lock", required=True)
    sub.add_parser("demo")
    sub.add_parser("check")
    args = parser.parse_args(argv)

    if args.cmd == "scan":
        entries = [e.to_dict() for e in scan(args.workspace)]
        print(json.dumps(entries, indent=2, sort_keys=True))
        return 0
    if args.cmd == "lock":
        lock = write_lock(args.workspace, args.out)
        print(f"locked {lock['entry_count']} entries -> {args.out}")
        return 0
    if args.cmd == "verify":
        findings = verify(args.workspace, load_lock(args.lock))
        if not findings:
            print("verify: 0 findings — workspace matches its lockfile")
            return 0
        for f in findings:
            print(f"{f['type']}: {f['entry']} ({f['detail']})")
        print(f"verify: {len(findings)} finding(s)")
        return 1
    if args.cmd == "demo":
        for line in run_demo():
            print(line)
        return 0
    if args.cmd == "check":
        return _check()
    return 2


if __name__ == "__main__":
    sys.exit(main())
