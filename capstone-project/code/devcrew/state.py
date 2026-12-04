"""The shared state: DevCrew's "spec board". Every agent reads it and writes to it (Class 1).

LangGraph passes this dict from node to node. Each node returns only the keys it changed.
`specs` has a REDUCER (merge_specs): when parallel developer agents each return their own
updated spec, LangGraph merges them by spec id instead of one overwriting the other.
"""

from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict

Status = Literal["todo", "in_progress", "in_review", "done", "escalated"]


class Spec(TypedDict, total=False):
    id: str                      # "A", "B", "C"
    key: str                     # stable name used by evals / hidden tests, e.g. "reset_tokens"
    title: str
    acceptance_criteria: list[str]
    covers_criteria: list[int]   # which PRD acceptance criteria this spec delivers (traceability)
    depends_on: list[str]
    complexity: Literal["low", "medium", "high"]
    files: list[str]             # files this spec may change (least privilege, Class 7-8)
    skill: str                   # picked by the supervisor (Class 6)
    assigned_to: str | None
    status: Status
    review_rounds: int
    feedback: list[str]
    branch: str
    cost: float


def merge_specs(old: list[Spec], new: list[Spec]) -> list[Spec]:
    """Reducer: update specs by id, keep the order, add new ones at the end.
    Returning [{"id": "__reset__"}] first replaces the whole board (used when re-planning)."""
    if new and new[0].get("id") == "__reset__":
        return list(new[1:])
    by_id = {s["id"]: dict(s) for s in old or []}
    order = [s["id"] for s in old or []]
    for s in new or []:
        if s["id"] in by_id:
            by_id[s["id"]].update(s)
        else:
            by_id[s["id"]] = dict(s)
            order.append(s["id"])
    return [by_id[i] for i in order]


class Settings(TypedDict, total=False):
    auto_approve: bool | None    # None = ask the human; True/False = answer automatically
    critic_on: bool              # Class 3: turn the PRD critic off to compare
    prompt_version: str          # Class 3/10: which PRD writer prompt (Prompt Hub)
    guardrails_on: bool          # Class 7: turn tool guardrails off to see the attack work
    use_memory: bool             # Class 5: lessons learned on/off
    dry_run: bool                # Class 6: delegate over A2A but don't write code


class DevCrewState(TypedDict, total=False):
    run_id: str
    trace_id: str
    request: str
    requested_by: str
    settings: Settings
    blocked_reason: str | None   # set by any guardrail that stops the run
    # Class 3: requirements
    prd: dict | None
    prd_feedback: list[str]
    prd_rounds: int
    prd_ok: bool
    # Class 4: planning
    specs: Annotated[list[Spec], merge_specs]
    plan_feedback: list[str]
    plan_rounds: int
    plan_problems: list[str]
    plan_approved: bool
    # Class 8: limits
    started_at: float
    cost_start: float
    alerts: Annotated[list[str], operator.add]
    stop_reason: str | None
    # Class 9: integration + PR
    integration_report: dict
    output_flags: dict           # {'block': [...], 'flag': [...], 'files': [...]}
    pr: dict
    pr_approved: bool
    pr_comment: str
