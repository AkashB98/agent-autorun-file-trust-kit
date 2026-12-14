"""agent-autorun-file-trust-kit: pin the files a coding agent auto-runs.

Inventory every auto-run surface in a workspace (agent hooks, editor
folder-open tasks, git hooks, npm lifecycle scripts, devcontainer
commands, MCP server commands), hash-pin each entry *and the local
files it transitively calls* in a lockfile, and flag silent changes
before the next run. Stdlib only, no network.
"""

__version__ = "0.1.0"
