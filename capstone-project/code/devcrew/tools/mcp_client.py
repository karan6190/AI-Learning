"""The MCP client side (Class 7): start the tool server, discover its tools, call them.

    async with connect(repo, guard=True, allow=["app/reset_tokens.py"]) as tools:
        print(tools.names)                       # discovery: "what tools do you have?"
        result = await tools.call("run_tests", {})

Every call records a span and sends the trace ID in MCP `_meta`, so the server's log
(mcp_calls.log next to the repo) shows the same trace ID: one trace across processes.
"""

from __future__ import annotations

import os
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from devcrew import tracing

CODE_DIR = Path(__file__).resolve().parents[2]


@dataclass
class ToolResult:
    text: str
    is_error: bool


class Tools:
    def __init__(self, session: ClientSession, listing):
        self.session = session
        self.listing = listing
        self.names = [t.name for t in listing]

    def describe(self) -> str:
        """Tool list for the LLM prompt: name, arguments, description."""
        lines = []
        for t in self.listing:
            args = ", ".join(k for k in (t.inputSchema.get("properties") or {}) if k != "ctx")
            lines.append(f"- {t.name}({args}): {t.description}")
        return "\n".join(lines)

    async def call(self, name: str, args: dict) -> ToolResult:
        trace_id, span_id = tracing.current()
        with tracing.span(f"mcp:{name}", **{k: str(v)[:40] for k, v in args.items() if k != "content"}) as sp:
            res = await self.session.call_tool(name, args, meta={"trace_id": trace_id, "parent_span": span_id})
            text = "\n".join(getattr(c, "text", "") for c in res.content)
            if res.isError:
                sp["status"] = "blocked" if "BLOCKED" in text else "error"
                sp["result"] = text[:60]
            else:
                sp["result"] = text.splitlines()[0][:50] if text else ""
            return ToolResult(text=text, is_error=bool(res.isError))


@asynccontextmanager
async def connect(repo: Path, *, guard: bool = True, allow: list[str] | None = None):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "devcrew.tools.mcp_server", "--repo", str(repo), "--guard", "on" if guard else "off",
              "--allow", ",".join(allow or [])],
        cwd=str(CODE_DIR),
        env={**os.environ, "PYTHONPATH": str(CODE_DIR), "PYTHONIOENCODING": "utf-8"},
    )
    with tracing.span("mcp:connect", guard=guard):
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listing = (await session.list_tools()).tools
                yield Tools(session, listing)
