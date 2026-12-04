"""Paths, environment and limits. Everything you might want to tweak lives here."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

# Windows consoles default to a legacy encoding; make sure emoji and box lines print.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Corporate networks often inspect HTTPS with their own certificate, which Python doesn't
# trust by default. truststore makes Python use the OS certificate store.
try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:
    pass

CODE_DIR = Path(__file__).resolve().parent.parent

try:  # optional: GROQ_API_KEY, MOCK_LLM, LANGSMITH_* from a .env file
    from dotenv import load_dotenv

    load_dotenv(CODE_DIR / ".env")
except ImportError:
    pass

SAMPLE_REPO = CODE_DIR / "sample_repo"
HIDDEN_TESTS = CODE_DIR / "evals" / "hidden_tests"
DATASETS = CODE_DIR / "evals" / "datasets"
PROMPTS = Path(__file__).resolve().parent / "prompts"
DATA = CODE_DIR / "data"  # memory store, traces, audit log, scorecards
DATA.mkdir(exist_ok=True)

# Sandboxes (copies of sample_repo the agents may change) live OUTSIDE the project folder,
# so OneDrive doesn't try to sync thousands of git files. Override with DEVCREW_WORKSPACE.
WORKSPACE = Path(os.getenv("DEVCREW_WORKSPACE", Path(tempfile.gettempdir()) / "devcrew_workspace"))

# 🛡️ L6 · Runtime limits (Class 8). "Autonomous doesn't mean unlimited."
LIMITS = {
    "max_prd_rounds": 3,        # Class 3: writer <-> critic
    "max_plan_rounds": 3,       # Class 4: planner <-> router
    "max_specs": 8,             # Class 4: plan guardrail
    "max_review_rounds": 3,     # Class 8: developer <-> reviewer
    "max_react_steps": 20,      # Class 7: tool calls per developer run
    "max_cost_per_run": 3.00,   # Class 8: dollars (illustrative prices, see llm.py)
    "max_minutes_per_run": 30,  # Class 8
    "max_failed_specs": 2,      # Class 8: circuit breaker
    "max_diff_lines": 800,      # Class 9: output guardrail
}
