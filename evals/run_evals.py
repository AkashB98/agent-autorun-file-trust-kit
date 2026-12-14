"""Golden evals: lock the clean fixture, plant one mutation per
scenario, and pin the exact finding set — including the two
transitive cases a naive lockfile misses, and the unpinnable case
that must be flagged as unpinnable rather than pretend-pinned.
Report is byte-stable: no timestamps, no absolute paths."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from autorun_trust.lockfile import build_lock  # noqa: E402
from autorun_trust.verify import verify  # noqa: E402
from autorun_trust.workspaces import MUTATIONS, apply_mutation, build_clean  # noqa: E402

HERE = Path(__file__).resolve().parent


def run() -> dict:
    scenarios = []
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        clean_root = build_clean(base / "clean")
        lock = build_lock(clean_root)
        unpinnable = [
            {"entry": e["id"], "reasons": e["unpinnable_reasons"]}
            for e in lock["entries"] if not e["pinnable"]
        ]
        scenarios.append({
            "name": "clean_control",
            "findings": verify(clean_root, lock),
            "entry_count": lock["entry_count"],
        })
        scenarios.append({"name": "unpinnable_flagged", "unpinnable": unpinnable})
        for name in MUTATIONS:
            root = build_clean(base / name)
            apply_mutation(root, name)
            scenarios.append({"name": name, "findings": verify(root, lock)})
    golden = json.loads((HERE / "golden.json").read_text(encoding="utf-8"))
    passed = scenarios == golden["scenarios"]
    return {
        "eval": "agent-autorun-file-trust-kit golden evals",
        "passed": passed,
        "scenario_count": len(scenarios),
        "scenarios": scenarios,
        "summary": {
            "clean_findings": len(scenarios[0]["findings"]),
            "mutations_caught": sum(1 for s in scenarios[2:] if s["findings"]),
            "mutations_total": len(MUTATIONS),
            "unpinnable_flagged": len(scenarios[1]["unpinnable"]),
        },
    }


if __name__ == "__main__":
    report = run()
    (HERE / "eval_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], sort_keys=True))
    print("PASS" if report["passed"] else "FAIL: scenarios differ from golden.json")
    sys.exit(0 if report["passed"] else 1)
