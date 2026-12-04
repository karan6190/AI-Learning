"""📜 Audit log (Class 9): a permanent record of who did what, when, and why.

Traces are for debugging and are often deleted after a few weeks. The audit log is for
accountability ("why did the AI change this file, and who approved it?") and is kept.
"""

from __future__ import annotations

import json
import time

from devcrew.config import DATA

AUDIT_FILE = DATA / "audit.jsonl"


def write(run_id: str, actor: str, action: str, **details) -> None:
    event = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "run_id": run_id, "actor": actor,
             "action": action, **details}
    with AUDIT_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")


def read(run_id: str | None = None) -> list[dict]:
    if not AUDIT_FILE.exists():
        return []
    events = [json.loads(l) for l in AUDIT_FILE.read_text(encoding="utf-8").splitlines() if l.strip()]
    return [e for e in events if run_id is None or e["run_id"] == run_id]
