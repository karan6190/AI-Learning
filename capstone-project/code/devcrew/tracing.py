"""A tiny tracer: one trace per DevCrew run, one span per step.

It works the same way as LangSmith or OpenTelemetry, just small enough to read in class:

    with tracing.trace("devcrew-run") as trace_id:     # starts a trace (the root span)
        with tracing.span("planner", specs=3):         # a child span
            ...

* Spans nest automatically (a contextvar remembers the current span).
* Across process / protocol boundaries (A2A, MCP) we pass the trace ID along by hand,
  in A2A `metadata` and MCP `_meta`, exactly like the A2A observability lab.
* waterfall(trace_id) prints the run as a timeline; save() writes it to data/traces/.

If LANGSMITH_TRACING=true and LANGSMITH_API_KEY are set, LangGraph ALSO sends its own trace to
LangSmith automatically. This local tracer is here so the class works offline, too.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar

from devcrew.config import DATA

_TRACES: dict[str, list[dict]] = {}
_LOCK = threading.Lock()
_CURRENT: ContextVar[tuple[str, str] | None] = ContextVar("devcrew_span", default=None)


def _new_id() -> str:
    return uuid.uuid4().hex[:8]


def current() -> tuple[str | None, str | None]:
    """(trace_id, span_id) of the span we're inside, for passing across a boundary."""
    ctx = _CURRENT.get()
    return ctx if ctx else (None, None)


@contextmanager
def span(name: str, *, trace_id: str | None = None, parent_id: str | None = None, **attrs):
    """Record one step. Yields a dict: put extra attributes in it (tokens, status, ...)."""
    ctx = _CURRENT.get()
    tid = trace_id or (ctx[0] if ctx else None)
    if tid is None:  # no trace running: still let the code run, just don't record
        yield dict(attrs)
        return
    pid = parent_id if parent_id is not None else (ctx[1] if ctx and ctx[0] == tid else None)
    rec = {"id": _new_id(), "parent": pid, "name": name, "start": time.time(), "end": None,
           "attrs": dict(attrs), "status": "ok"}
    token = _CURRENT.set((tid, rec["id"]))
    try:
        yield rec["attrs"]
    except Exception as e:
        rec["status"] = "error"
        rec["attrs"]["error"] = f"{type(e).__name__}: {e}"[:200]
        raise
    finally:
        rec["end"] = time.time()
        if "status" in rec["attrs"]:
            rec["status"] = rec["attrs"].pop("status")
        _CURRENT.reset(token)
        with _LOCK:
            _TRACES.setdefault(tid, []).append(rec)


@contextmanager
def trace(name: str, trace_id: str | None = None, **attrs):
    """Start a new trace. Yields its ID."""
    tid = trace_id or f"trace-{_new_id()}"
    with span(name, trace_id=tid, parent_id="", **attrs):
        yield tid


def spans(trace_id: str) -> list[dict]:
    with _LOCK:
        return sorted(_TRACES.get(trace_id, []), key=lambda s: s["start"])


def save(trace_id: str) -> str:
    folder = DATA / "traces"
    folder.mkdir(exist_ok=True)
    path = folder / f"{trace_id}.json"
    path.write_text(json.dumps(spans(trace_id), indent=2))
    return str(path)


_ICON = {"ok": "  ", "error": "❌", "blocked": "🛡️", "failed": "❌", "escalated": "🚨", "waiting": "👤"}


def waterfall(trace_id: str, *, max_depth: int = 6, hide_llm: bool = False, width: int = 28) -> None:
    """Print the trace as a timeline: one row per span, bars show when it ran."""
    all_spans = spans(trace_id)
    if not all_spans:
        print("  (no spans recorded)")
        return
    t0 = min(s["start"] for s in all_spans)
    t1 = max(s["end"] or s["start"] for s in all_spans)
    total = max(t1 - t0, 1e-6)
    children: dict[str | None, list[dict]] = {}
    ids = {s["id"] for s in all_spans}
    for s in all_spans:
        parent = s["parent"] if s["parent"] in ids else None
        children.setdefault(parent, []).append(s)

    print(f"\n  🧵 {trace_id}   total {total:.2f}s   ({len(all_spans)} spans)")
    print(f"  {'step':<46} {'time':>7}  timeline")

    def show(node: dict, depth: int) -> None:
        if hide_llm and node["name"].startswith("llm:"):
            return
        if depth > max_depth:
            return
        dur = (node["end"] or node["start"]) - node["start"]
        a = int((node["start"] - t0) / total * width)
        b = max(a + 1, int(((node["end"] or node["start"]) - t0) / total * width))
        bar = " " * a + "█" * (b - a)
        extra = {k: v for k, v in node["attrs"].items() if k in ("tokens", "result", "agent", "spec", "reason", "error")}
        label = ("  " * depth + node["name"])[:44]
        icon = _ICON.get(node["status"], "  ")
        print(f"  {icon}{label:<44} {dur:>6.2f}s  |{bar:<{width}}| {_fmt(extra)}")
        for child in sorted(children.get(node["id"], []), key=lambda s: s["start"]):
            show(child, depth + 1)

    for root in children.get(None, []):
        show(root, 0)


def _fmt(d: dict) -> str:
    return " ".join(f"{k}={str(v)[:38]}" for k, v in d.items())


def summary(trace_id: str) -> dict:
    s = spans(trace_id)
    llm = [x for x in s if x["name"].startswith("llm:")]
    return {
        "spans": len(s),
        "llm_calls": len(llm),
        "tokens": sum(x["attrs"].get("tokens", 0) for x in llm),
        "errors": sum(x["status"] in ("error", "failed") for x in s),
        "guardrail_blocks": sum(x["status"] == "blocked" for x in s),
    }
