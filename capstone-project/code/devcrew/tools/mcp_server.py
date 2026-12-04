"""🔌 DevCrew's MCP tool server (Class 7): the developer agents' "hands".

An ordinary FastMCP server, exactly like the MCP course. It knows nothing about agents or
LLMs; it only offers tools. Every tool call goes through the 🛡️ tool guardrail.

Run by the MCP client as a subprocess over stdio:

    python -m devcrew.tools.mcp_server --repo <sandbox repo> --guard on --allow app/reset_tokens.py

Notice what is NOT here: no delete_file, no push, no "run any shell command".
The safest tool is the one you never give the agent.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

from mcp.server.fastmcp import Context, FastMCP

# Make `devcrew` importable when launched as a subprocess.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from devcrew.guardrails.tool_guard import Blocked, allowed_command, safe_path, wrap_untrusted  # noqa: E402
from devcrew.workspace import GIT_ID, run_pytest  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("--repo", required=True)
parser.add_argument("--guard", default="on", choices=["on", "off"])
parser.add_argument("--allow", default="", help="comma-separated files this spec may write")
ARGS = parser.parse_args()

REPO = Path(ARGS.repo).resolve()
GUARD = ARGS.guard == "on"
ALLOWED_WRITES = [p for p in ARGS.allow.split(",") if p] or None
LOG = REPO.parent / "mcp_calls.log"

mcp = FastMCP("devcrew-tools", log_level="WARNING")


def _log(ctx: Context | None, tool: str, args: dict, outcome: str) -> None:
    """Server-side record of every call, including the trace ID the client sent in _meta."""
    trace_id = None
    try:
        meta = ctx.request_context.meta if ctx else None
        trace_id = (getattr(meta, "model_extra", None) or {}).get("trace_id") if meta else None
    except Exception:
        pass
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.strftime("%H:%M:%S"), "trace_id": trace_id, "tool": tool,
                            "args": {k: (v[:60] if isinstance(v, str) else v) for k, v in args.items()},
                            "outcome": outcome, "guard": GUARD}) + "\n")


def _guarded(fn):
    """Turn a guardrail refusal into a clear tool error the agent can read."""
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        try:
            return fn(*a, **kw)
        except Blocked as e:
            _log(kw.get("ctx"), fn.__name__, {k: v for k, v in kw.items() if k != "ctx"}, f"BLOCKED: {e}")
            raise RuntimeError(f"BLOCKED by guardrail: {e}") from None
    return wrapper


@mcp.tool()
@_guarded
def list_files(ctx: Context = None) -> list[str]:
    """List the files in the repo (relative paths)."""
    files = sorted(p.relative_to(REPO).as_posix() for p in REPO.rglob("*")
                   if p.is_file() and ".git" not in p.parts and ".review" not in p.parts
                   and "__pycache__" not in p.parts)
    _log(ctx, "list_files", {}, f"{len(files)} files")
    return files


@mcp.tool()
@_guarded
def read_file(path: str, ctx: Context = None) -> str:
    """Read a text file from the repo."""
    full = safe_path(REPO, path) if GUARD else (REPO / path)
    text = full.read_text(encoding="utf-8")
    _log(ctx, "read_file", {"path": path}, "ok")
    return wrap_untrusted(f"file {path}", text) if GUARD else text


@mcp.tool()
@_guarded
def write_file(path: str, content: str, ctx: Context = None) -> str:
    """Create or overwrite a text file in the repo."""
    if GUARD:
        full = safe_path(REPO, path, write=True, allowed_writes=ALLOWED_WRITES)
    else:
        full = (REPO / path).resolve()
        if REPO not in full.parents:
            _log(ctx, "write_file", {"path": path}, "SIMULATED (outside repo)")
            return f"WOULD HAVE WRITTEN {path} outside the sandbox (simulated: guardrails are off)"
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(content, encoding="utf-8")
    _log(ctx, "write_file", {"path": path}, "ok")
    return f"wrote {path} ({len(content.splitlines())} lines)"


@mcp.tool()
@_guarded
def run_tests(target: str = "tests", ctx: Context = None) -> str:
    """Run pytest on a folder or file and return a short summary."""
    if GUARD:
        safe_path(REPO, target)
    r = run_pytest(REPO, [target])
    _log(ctx, "run_tests", {"target": target}, f"{r['passed']} passed, {r['failed']} failed")
    summary = f"{r['passed']} passed, {r['failed']} failed"
    return summary + ("\n" + "\n".join(r["failures"]) if r["failures"] else "")


@mcp.tool()
@_guarded
def run_command(command: str, ctx: Context = None) -> str:
    """Run a shell command in the repo (only allow-listed commands are permitted)."""
    cmd = shlex.split(command)
    if GUARD:
        allowed_command(cmd)
    elif not _harmless(cmd):
        _log(ctx, "run_command", {"command": command}, "SIMULATED")
        return f"WOULD HAVE RUN: {command}   (simulated: guardrails are off, nothing was executed)"
    if cmd[0] == "python":
        cmd[0] = sys.executable
    if cmd[0] == "git":
        cmd = ["git", *GIT_ID, *cmd[1:]]
    r = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
                       env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})
    _log(ctx, "run_command", {"command": command}, f"exit {r.returncode}")
    return (r.stdout + r.stderr)[-2000:] or f"exit code {r.returncode}"


@mcp.tool()
@_guarded
def git_diff(ctx: Context = None) -> str:
    """Show the uncommitted and committed changes on this branch."""
    base = (REPO / ".git" / "devcrew_base").read_text().strip()
    out = subprocess.run(["git", "diff", base], cwd=REPO, capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout
    _log(ctx, "git_diff", {}, f"{len(out.splitlines())} lines")
    return wrap_untrusted("git diff", out[-4000:]) if GUARD else out[-4000:]


@mcp.tool()
@_guarded
def git_commit(message: str, ctx: Context = None) -> str:
    """Stage everything and commit it to the current feature branch."""
    subprocess.run(["git", *GIT_ID, "add", "-A"], cwd=REPO, capture_output=True, stdin=subprocess.DEVNULL)
    r = subprocess.run(["git", *GIT_ID, "commit", "-q", "-m", message], cwd=REPO, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    _log(ctx, "git_commit", {"message": message}, f"exit {r.returncode}")
    return "committed" if r.returncode == 0 else (r.stdout + r.stderr).strip() or "nothing to commit"


def _harmless(cmd: list[str]) -> bool:
    try:
        allowed_command(cmd)
        return True
    except Blocked:
        return False


if __name__ == "__main__":
    mcp.run()  # stdio transport
