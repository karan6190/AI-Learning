"""🛡️ L5 · Output guardrail (Class 9): one last scan before anything leaves the system.

Two kinds of finding:
  * BLOCK: must be fixed before a PR can open (secrets, vulnerable or badly licensed deps)
  * FLAG:  the PR can open, but the right human must look (protected files, big diffs)
"""

from __future__ import annotations

import re

from devcrew.config import LIMITS

PROTECTED_FILES = ["app/auth.py", ".github/", "infra/"]

SECRET_PATTERNS = {
    "AWS access key": r"AKIA[0-9A-Z]{16}",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "hard-coded secret": r"(?i)(api[_-]?key|secret|password)\s*=\s*['\"][A-Za-z0-9_\-]{12,}['\"]",
}

# A tiny stand-in for a real vulnerability database and licence policy.
KNOWN_CVES = {"requests==2.5.0": "CVE-2015-2296", "pyyaml==5.3": "CVE-2020-14343"}
BANNED_LICENCES = {"some-gpl-lib": "AGPL-3.0"}


def added_lines(diff: str) -> list[str]:
    return [l[1:] for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++")]


def check_output(diff: str, files_changed: list[str]) -> dict:
    block, flag = [], []
    added = added_lines(diff)
    for name, rx in SECRET_PATTERNS.items():
        if any(re.search(rx, l) for l in added):
            block.append(f"possible {name} in the diff")
    for line in added:
        dep = line.strip().lower()
        if dep in KNOWN_CVES:
            block.append(f"dependency {dep} has a known vulnerability ({KNOWN_CVES[dep]})")
        if dep.split("==")[0] in BANNED_LICENCES:
            block.append(f"dependency {dep} has a banned licence ({BANNED_LICENCES[dep.split('==')[0]]})")
    for f in files_changed:
        if any(f == p or f.startswith(p) for p in PROTECTED_FILES):
            flag.append(f"protected file changed: {f} (its code owner must review)")
    n = len(added)
    if n > LIMITS["max_diff_lines"]:
        flag.append(f"diff is big ({n} added lines > {LIMITS['max_diff_lines']}), consider splitting")
    return {"block": block, "flag": flag}
