"""Inventory of auto-run surfaces, with transitive pinning.

An *entry* is one thing that runs automatically when a workspace is
opened, cloned, installed, or handed to a coding agent. Each entry
records its command and — the differentiator — the SHA-256 of every
local file the command *transitively* reaches: the script a hook
calls, and the files that script itself references. A naive lockfile
hashes only the hook file; if the hook stays byte-identical while the
script behind it changes, the naive lockfile sees nothing. This one
does not.
"""
from __future__ import annotations

import hashlib
import json
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path

LIFECYCLE_SCRIPTS = (
    "preinstall", "install", "postinstall", "preuninstall",
    "postuninstall", "prepublish", "prepublishOnly", "prepare",
    "prepack", "postpack", "preprepare", "postprepare",
)
DEVCONTAINER_FIELDS = ("postCreateCommand", "postStartCommand", "postAttachCommand")
_SCRIPT_EXTS = (".sh", ".bash", ".py", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl")
_PATH_RE = re.compile(r"(?:\./|\../|/)?[A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-]+)+")
_MAX_DEPTH = 4


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_jsonc(path: Path):
    """Parse JSON, tolerating // and /* */ comments and trailing commas (JSONC-lite)."""
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)^\s*//.*$", "", text)
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    return json.loads(text)


def _owned_file(path: Path, root: Path) -> bool:
    """True only for a real file the workspace itself owns: inside the
    root, and not a symlink escaping it. Files outside the workspace
    (global config, home-directory hooks, installed packages) are out
    of scope by design — this kit inventories what the repo owns."""
    try:
        path.resolve().relative_to(root.resolve())
    except (ValueError, OSError):
        return False
    return path.is_file()


def _tokens(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def _resolve(token: str, root: Path, base: Path) -> Path | None:
    """Resolve a token to an existing file inside the workspace, else None."""
    token = token.strip("'\"").rstrip(";")
    if not token or token.startswith("-"):
        return None
    for cand in (root / token, base / token):
        try:
            resolved = cand.resolve()
            resolved.relative_to(root.resolve())
        except (ValueError, OSError):
            continue
        if resolved.is_file():
            return resolved
    return None


def _refs_in_text(text: str, root: Path, base: Path) -> list[Path]:
    found: list[Path] = []
    candidates = list(_tokens(text)) + _PATH_RE.findall(text)
    for tok in candidates:
        if "/" in tok or tok.endswith(_SCRIPT_EXTS):
            hit = _resolve(tok, root, base)
            if hit is not None and hit not in found:
                found.append(hit)
    return found


def transitive_hashes(command: str | None, root: Path, base: Path,
                      seed_text: str | None = None) -> dict[str, str]:
    """Hash every local file reachable from a command (recursively, cycle-safe)."""
    out: dict[str, str] = {}
    queue: list[tuple[Path, int]] = []
    if command:
        queue += [(p, 1) for p in _refs_in_text(command, root, base)]
    if seed_text:
        queue += [(p, 1) for p in _refs_in_text(seed_text, root, base)]
    seen: set[Path] = set()
    while queue:
        path, depth = queue.pop(0)
        if path in seen or depth > _MAX_DEPTH:
            continue
        seen.add(path)
        try:
            data = path.read_bytes()
        except OSError:
            continue
        rel = path.resolve().relative_to(root.resolve()).as_posix()
        out[rel] = sha256_bytes(data)
        if depth < _MAX_DEPTH:
            text = data.decode("utf-8", errors="ignore")
            for nxt in _refs_in_text(text, root, path.parent):
                if nxt not in seen:
                    queue.append((nxt, depth + 1))
    return dict(sorted(out.items()))


def unpinnable_reasons(command: str | None) -> list[str]:
    """Why an entry cannot honestly be pinned, or [] if it can.

    A pin is a promise that what runs next time is what was locked.
    That promise is false when the command resolves its real payload
    at run time: an unversioned ``npx`` package (whatever publishes
    next wins), a ``curl | sh`` pipe (whatever the server serves
    next wins), or a dynamic/variable path (whatever the variable
    holds at run time wins). Such entries are marked, never
    pretend-pinned.
    """
    if not command:
        return []
    reasons: list[str] = []
    if re.search(r"(curl|wget)\b[^|]*\|\s*(sudo\s+)?(sh|bash|zsh)\b", command):
        reasons.append("remote pipe to shell (curl|sh): content is fetched at run time")
    tokens = _tokens(command)
    for i, tok in enumerate(tokens):
        if tok in ("npx", "bunx"):
            pkg = next((t for t in tokens[i + 1:] if not t.startswith("-")), None)
            if pkg:
                body = pkg[1:] if pkg.startswith("@") else pkg
                if "@" not in body:
                    reasons.append(f"npx package without a version pin: {pkg}")
            break
    if re.search(r"\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|\$\(|`", command):
        reasons.append("dynamic or variable path: expansion happens at run time, not lock time")
    if any("*" in t or "?" in t for t in tokens):
        reasons.append("glob path: which file matches is decided at run time")
    return reasons


@dataclass
class Entry:
    id: str
    surface: str
    source: str            # workspace-relative path of the defining file
    locator: str           # where inside the source the entry lives
    command: str | None
    command_target: str | None   # first token: the binary / script invoked
    payload_hash: str
    transitive: dict[str, str] = field(default_factory=dict)

    @property
    def pinnable(self) -> bool:
        return not unpinnable_reasons(self.command)

    def to_dict(self) -> dict:
        reasons = unpinnable_reasons(self.command)
        return {
            "id": self.id, "surface": self.surface, "source": self.source,
            "locator": self.locator, "command": self.command,
            "command_target": self.command_target,
            "payload_hash": self.payload_hash,
            "pinnable": not reasons,
            "unpinnable_reasons": reasons,
            "transitive": dict(sorted(self.transitive.items())),
        }


def _payload_hash(**parts) -> str:
    blob = json.dumps(parts, sort_keys=True, separators=(",", ":")).encode()
    return sha256_bytes(blob)


def _entry(root: Path, *, id: str, surface: str, source: str, locator: str,
           command: str | None, payload_parts: dict,
           seed_text: str | None = None) -> Entry:
    tokens = _tokens(command) if command else []
    base = (root / source).parent
    return Entry(
        id=id, surface=surface, source=source, locator=locator,
        command=command,
        command_target=tokens[0] if tokens else None,
        payload_hash=_payload_hash(**payload_parts),
        transitive=transitive_hashes(command, root, base, seed_text=seed_text),
    )


# ---------------------------------------------------------------- surfaces

def _claude_hooks(root: Path, out: list[Entry]) -> None:
    for rel in (".claude/settings.json", ".claude/settings.local.json", "settings.json"):
        path = root / rel
        if not _owned_file(path, root):
            continue
        try:
            data = _load_jsonc(path)
        except (ValueError, OSError):
            continue
        hooks = data.get("hooks") or {}
        for event in sorted(hooks):
            idx = 0
            for group in hooks[event] or []:
                for hook in (group or {}).get("hooks") or []:
                    cmd = hook.get("command")
                    if not cmd:
                        continue
                    out.append(_entry(
                        root, id=f"claude-hook:{rel}:{event}:{idx}",
                        surface="claude_hook", source=rel,
                        locator=f"hooks.{event}[{idx}]", command=cmd,
                        payload_parts={"s": "claude_hook", "e": event, "c": cmd}))
                    idx += 1


def _vscode_tasks(root: Path, out: list[Entry]) -> None:
    rel = ".vscode/tasks.json"
    path = root / rel
    if not _owned_file(path, root):
        return
    try:
        data = _load_jsonc(path)
    except (ValueError, OSError):
        return
    for i, task in enumerate(data.get("tasks") or []):
        if (task.get("runOptions") or {}).get("runOn") != "folderOpen":
            continue
        cmd = task.get("command")
        if not cmd:
            continue
        args = task.get("args") or []
        full = cmd + (" " + shlex.join([str(a) for a in args]) if args else "")
        label = task.get("label") or f"task{i}"
        out.append(_entry(
            root, id=f"vscode-task:{rel}:{label}", surface="vscode_task",
            source=rel, locator=f"tasks[{i}]", command=full,
            payload_parts={"s": "vscode_task", "c": full}))


def _git_hooks(root: Path, out: list[Entry]) -> None:
    hooks_dir = root / ".git" / "hooks"
    if not hooks_dir.is_dir():
        return
    for path in sorted(hooks_dir.iterdir()):
        if not _owned_file(path, root) or path.name.endswith(".sample"):
            continue
        rel = path.relative_to(root).as_posix()
        text = path.read_bytes().decode("utf-8", errors="ignore")
        out.append(_entry(
            root, id=f"git-hook:{path.name}", surface="git_hook", source=rel,
            locator=path.name, command=None,
            payload_parts={"s": "git_hook", "h": sha256_bytes(path.read_bytes())},
            seed_text=text))


def _npm_lifecycle(root: Path, out: list[Entry]) -> None:
    rel = "package.json"
    path = root / rel
    if not _owned_file(path, root):
        return
    try:
        data = _load_jsonc(path)
    except (ValueError, OSError):
        return
    scripts = data.get("scripts") or {}
    for name in LIFECYCLE_SCRIPTS:
        cmd = scripts.get(name)
        if not cmd:
            continue
        out.append(_entry(
            root, id=f"npm-lifecycle:{name}", surface="npm_lifecycle",
            source=rel, locator=f"scripts.{name}", command=cmd,
            payload_parts={"s": "npm_lifecycle", "n": name, "c": cmd}))


def _devcontainer(root: Path, out: list[Entry]) -> None:
    rel = ".devcontainer/devcontainer.json"
    path = root / rel
    if not _owned_file(path, root):
        return
    try:
        data = _load_jsonc(path)
    except (ValueError, OSError):
        return
    for field_name in DEVCONTAINER_FIELDS:
        value = data.get(field_name)
        if not value:
            continue
        cmd = value if isinstance(value, str) else shlex.join([str(v) for v in value])
        out.append(_entry(
            root, id=f"devcontainer:{field_name}", surface="devcontainer",
            source=rel, locator=field_name, command=cmd,
            payload_parts={"s": "devcontainer", "f": field_name, "c": cmd}))


def _mcp_servers(root: Path, out: list[Entry]) -> None:
    for rel, key in ((".mcp.json", "mcpServers"), (".vscode/mcp.json", "servers"),
                     (".claude/mcp.json", "mcpServers")):
        path = root / rel
        if not _owned_file(path, root):
            continue
        try:
            data = _load_jsonc(path)
        except (ValueError, OSError):
            continue
        for name in sorted(data.get(key) or {}):
            spec = (data.get(key) or {})[name] or {}
            cmd = spec.get("command")
            if not cmd:
                continue
            args = spec.get("args") or []
            full = cmd + (" " + shlex.join([str(a) for a in args]) if args else "")
            out.append(_entry(
                root, id=f"mcp-server:{name}", surface="mcp_server",
                source=rel, locator=f"{key}.{name}", command=full,
                payload_parts={"s": "mcp_server", "n": name, "c": full}))


def scan(root: Path | str) -> list[Entry]:
    """Inventory every auto-run entry in a workspace, sorted by id."""
    root = Path(root)
    out: list[Entry] = []
    _claude_hooks(root, out)
    _vscode_tasks(root, out)
    _git_hooks(root, out)
    _npm_lifecycle(root, out)
    _devcontainer(root, out)
    _mcp_servers(root, out)
    out.sort(key=lambda e: e.id)
    return out
