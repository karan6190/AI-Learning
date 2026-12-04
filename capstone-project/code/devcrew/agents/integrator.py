"""🔗 Integration + 📬 pull request (Class 9).

    integrate()  approved specs are already merged into the integration repo. Now run the FULL
                 suite there (all tests + every hidden acceptance test), because specs that pass
                 alone can still break each other.
    check()      🛡️ output guardrail on the whole diff vs main
    open_pr()    write the PR (PR.md in the run folder) with the evidence a human needs

In real life open_pr() would call the GitHub MCP server (as in the MCP course) with a token that
may OPEN pull requests but never merge them. Here it writes a local file, so nothing leaves
your machine.
"""

from __future__ import annotations

from devcrew import tracing, workspace
from devcrew.guardrails.output_guard import check_output


def integrate(run_id: str, specs: list[dict]) -> dict:
    integ = workspace.run_dir(run_id) / "integration"
    keys = [s.get("key", "") for s in specs if s.get("status") == "done"]
    with tracing.span("integrate", specs=len(keys)) as sp:
        hidden = workspace.install_hidden_tests(integ, keys)
        try:
            report = workspace.run_pytest(integ, ["tests", *hidden])
        finally:
            workspace.remove_hidden_tests(integ)
        sp["result"] = f"{report['passed']} passed, {report['failed']} failed"
        if not report["ok"]:
            sp["status"] = "failed"
    return {"passed": report["passed"], "failed": report["failed"], "ok": report["ok"], "failures": report["failures"]}


def check(run_id: str) -> dict:
    integ = workspace.run_dir(run_id) / "integration"
    base = workspace.git(integ, "rev-parse", "origin/main")
    diff = workspace.diff(integ, base)
    files = [p for _, p in workspace.files_changed(integ, base)]
    with tracing.span("output_guard") as sp:
        result = check_output(diff, files)
        result["files"] = files
        result["diff_lines"] = len(diff.splitlines())
        if result["block"]:
            sp["status"] = "blocked"
            sp["reason"] = result["block"][0]
    return result


def open_pr(state: dict, trace_path: str | None = None) -> dict:
    run_id = state["run_id"]
    specs = state.get("specs", [])
    rep = state.get("integration_report", {})
    out = state.get("output_flags", {}) or {}
    rows = "\n".join(
        f"| {s['id']} | {s['title']} | {s.get('assigned_to') or '-'} | {s.get('review_rounds', 0)} | "
        f"{'✅ done' if s['status'] == 'done' else '🚨 ' + s['status']} |" for s in specs)
    crit = "\n".join(f"- {c}" for c in (state.get("prd") or {}).get("acceptance_criteria", []))
    flags = "\n".join(f"- ⚠️ {f}" for f in out.get("flag", [])) or "- none"
    body = f"""# {(state.get('prd') or {}).get('title', 'DevCrew change')}

**Request:** {state.get('request')}

## Acceptance criteria (from the PRD)
{crit}

## What changed, by spec
| Spec | Title | Agent | Review rounds | Status |
|------|-------|-------|---------------|--------|
{rows}

Files: {', '.join(out.get('files', []))}

## Evidence
- Full test suite after merge: {rep.get('passed', 0)} passed, {rep.get('failed', 0)} failed
- Output guardrail flags:
{flags}
- Cost so far: ${state.get('_cost', 0):.4f}
- Trace: {trace_path or '(see data/traces/)'}

> Opened by DevCrew. **A human must approve before merge.** The bot cannot merge.
"""
    path = workspace.run_dir(run_id) / "PR.md"
    path.write_text(body, encoding="utf-8")
    with tracing.span("open_pr", result=str(path)):
        pass
    return {"path": str(path), "branch": f"devcrew/{run_id}", "body": body}
