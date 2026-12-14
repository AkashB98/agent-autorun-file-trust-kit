# agent-autorun-file-trust-kit

**The most dangerous file in a repo is the one nobody remembers writing — because it runs by itself.**

Open a folder, clone a project, run `npm install`, or hand a workspace to a coding agent, and a set of files executes automatically: agent hooks, editor folder-open tasks, git hooks, install lifecycle scripts, devcontainer setup commands, MCP server commands. If one of those changes silently — in a pull request nobody read closely, a dependency's install script, a "harmless" config tweak — the next run executes the new version with your credentials and your machine. This kit inventories every auto-run surface a workspace owns, hash-pins it in a lockfile, and re-scans before the next run so a silent change is a finding, not a surprise.

## The differentiator: transitive pinning

A naive lockfile hashes the hook file. But a hook is usually one line — `bash scripts/lint.sh` — and the real payload is the script behind it, and the helper behind *that*. Change any of those and the hook file stays byte-identical, so the naive lockfile sees nothing.

This kit pins **transitively**: every entry records the SHA-256 of each local file its command reaches, recursively (depth 4, cycle-safe). The golden evals plant exactly the case a naive lockfile misses — twice:

| Planted change | Files that changed | Result |
|---|---|---|
| Direct transitive | `scripts/setup.js` only; `package.json` untouched | `transitive-target-changed` on `postinstall` |
| Deep transitive | `scripts/helper.sh` only; hook + its direct script untouched | `transitive-target-changed` on all 3 dependent entries |

## Honest pins: the `unpinnable` mark

Some entries cannot honestly be pinned, and this kit says so instead of pretend-pinning them. An entry is marked `"pinnable": false` in scan and lockfile output, with reasons, when its command:

- runs an **`npx` package without a version** — whatever publishes next is what runs next;
- pipes a **remote fetch into a shell** (`curl … | sh`) — the payload is decided at run time;
- uses a **dynamic or variable path** (`$VAR`, `$(…)`, backticks) or a **glob** — expansion happens at run time, not lock time.

The clean fixture carries one such entry on purpose (a folder-open task running unversioned `npx sample-runner`), and a golden eval pins that it is flagged, not silently trusted. An unpinnable mark is a disclosure in the inventory, not a verify finding — the entry's own definition is still compared, but nobody should mistake its pin for a guarantee.

## Inventory surfaces

| Surface | Source | What counts |
|---|---|---|
| Claude Code hooks | `.claude/settings.json`, `.claude/settings.local.json`, `settings.json` | every hook `command` |
| Editor tasks | `.vscode/tasks.json` | only tasks with `runOptions.runOn: "folderOpen"` |
| Git hooks | `.git/hooks/*` | every hook except `*.sample` |
| npm lifecycle | `package.json` | only lifecycle scripts (`postinstall`, `prepare`, `prepack`, …) — not `test`, not arbitrary scripts |
| Devcontainer | `.devcontainer/devcontainer.json` | `postCreateCommand`, `postStartCommand`, `postAttachCommand` |
| MCP servers | `.mcp.json`, `.vscode/mcp.json`, `.claude/mcp.json` | each server's `command` + args |

> **MCP note:** the sibling build `mcp-gateway-governance-kit` governs MCP *standing access* — catalogs, scopes, grants — but it does not allowlist the `command` a server entry launches. That launch command is an auto-run surface, so it is inventoried here; access governance stays there.

**Scope cuts, deliberately:**
- **Workspace-owned files only.** Inventory and transitive resolution never leave the workspace root — no global config, no home-directory hooks, and a symlink escaping the root is not followed or pinned.
- **No npm lockfile rebuilding.** `package-lock.json` integrity for `node_modules` is npm's own surface; this kit pins the lifecycle *scripts* in `package.json` and does not re-implement npm's integrity checking.
- **No scheduled tasks.** Cron/systemd entries were cut — a different threat surface that would bloat the kit.

## Finding types

| Type | Meaning |
|---|---|
| `content-changed` | the entry's own definition changed |
| `new-autorun-file-added` | an auto-run entry exists that the lock never pinned |
| `command-target-swapped` | the invoked binary/script (first token) changed — same task, different program |
| `transitive-target-changed` | a file the command reaches changed, appeared, or vanished while the entry itself is byte-identical |
| `removed` | a pinned entry is gone |

## Quickstart

```bash
python3 -m autorun_trust.cli scan <workspace>                       # inventory as JSON
python3 -m autorun_trust.cli lock <workspace> --out autorun.lock.json
python3 -m autorun_trust.cli verify <workspace> --lock autorun.lock.json   # exit 1 on findings
python3 -m autorun_trust.cli demo                                   # transitive catch, live
python3 -m autorun_trust.cli check                                  # clean silent + all mutations caught
```

## Prior art

Execlock (Show HN, Dec 13, 2026) raised the same alarm — files that execute on open are an under-watched attack surface. This kit is an original implementation inspired by that problem statement; no Execlock code is used. The additions here are the cross-tool inventory (six surfaces, not one editor), transitive pinning, and the unpinnable disclosure.

## Tests & evals

```bash
python3 -m unittest discover -s tests   # 18 tests, stdlib only, sockets blocked in the no-network test
python3 evals/run_evals.py              # 8 golden scenarios
```

Seeded results, computed on the synthetic fixtures: clean control **0 findings**; **6/6 planted mutations caught** with the exact expected finding types (the deep-transitive plant flags 3 entries); **1 unpinnable entry flagged** as designed. `evals/eval_report.json` is committed and byte-identical across runs (md5 `d7d5ca279c182f7641571f74210bc9ab`). Those are fixture scores, not a claim about real-world workspaces.

## Honest limits

- **Static reachability only.** Transitive pinning follows literal local paths in commands and in the files they reach. A script that builds a path at run time, downloads its payload, or execs a computed string is beyond static reach — which is exactly why the unpinnable mark exists for the patterns that can be recognised.
- **JSONC-lite parsing.** Settings/task/devcontainer files are parsed as JSON with comments and trailing commas tolerated; exotic JSONC (unquoted keys, string concatenation) is out of scope.
- **First token is the target.** `command-target-swapped` compares the invoked program; a swap hidden behind `env`, `xargs`, or a shell alias chain needs a human read of the diff — the lockfile diff is kept small and reviewable for that reason.
- **Fixtures only.** All sample workspaces are fictional and generated in code (`autorun_trust/workspaces.py`); no real project or personal data is used anywhere.

Stdlib only. No network. Sample data only.

## What this proves

Built for a forward-deployed / applied-AI portfolio: it treats "the agent runs code on your machine" as a reliability-and-trust problem, inventories the real auto-run surfaces across the tools an agent actually touches, and refuses to overclaim — transitive where static analysis can honestly reach, explicitly unpinnable where it cannot.
