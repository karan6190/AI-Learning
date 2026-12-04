"""🛡️ L3 · Identity & A2A guardrail (Class 6): who is allowed to receive work?

  * the agent must be on the APPROVED list (a fake agent can publish a card, but it can't
    get itself approved)
  * it must actually advertise the skill the spec needs
  * it must declare an auth scheme, and we only call it with a token issued for THAT agent
"""

from __future__ import annotations

APPROVED_AGENTS = {"backend-agent", "frontend-agent", "data-agent"}


def check_agent(card: dict | None, skill: str) -> str | None:
    if card is None:
        return f"no registered agent has skill {skill!r}"
    name = card.get("name", "?")
    if name not in APPROVED_AGENTS:
        return f"agent {name!r} is not on the approved list"
    if skill not in {s["id"] for s in card.get("skills", [])}:
        return f"agent {name!r} does not advertise skill {skill!r}"
    if not card.get("securitySchemes"):
        return f"agent {name!r} declares no auth scheme"
    return None
