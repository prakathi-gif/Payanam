"""Who should work next, and why. Plain Python, so every choice can be explained."""
from ..core.coordinator import Candidate
from ..core.models import Disruption, Problem


def first_agent(event: Disruption) -> tuple[str, str]:
    if event.kind.startswith("transport"):
        return "transport", "the disruption hit a ride, so new rides come first"
    return "itinerary", "the disruption hit a visit, not a ride"


def helpers(first: str, valid: list[Candidate], rejected: list[Candidate]) -> dict[str, str]:
    """Which other agents could improve on the first agent's offers.

    An invalid offer is worth rescuing if it would lose less than the best
    valid one. Without this, a slow bus that happens to fit would hide a
    flight that is only a little over budget.
    """
    best = valid[0].loss.total if valid else float("inf")
    needed: dict[str, str] = {}
    for c in rejected:
        if c.loss is None or c.loss.total >= best:
            continue
        if any(p.rule == "unresolved" and p.agent == first for p in c.problems):
            continue  # leaving the disruption in place is not worth rescuing
        for p in c.problems:
            for agent in (["hotel", "itinerary"] if p.rule == "budget" else [p.agent]):
                if agent and agent != first:
                    needed.setdefault(agent, f"it may fix: {p.message}")
    return needed


def for_feedback(feedback: list[Problem]) -> dict[str, str]:
    """After a failed round, ask only the agents that can fix what failed."""
    asked: dict[str, str] = {}
    for p in feedback:
        for agent in ([p.agent] if p.agent else ["transport", "hotel", "itinerary"]):
            asked.setdefault(agent, f"round failed: {p.message}")
    return asked


def dependants(changed_items: list[str], affected: list[str], called: list[str], types: dict[str, str]) -> list[str]:
    """If a finished result was wrong, redo only agents whose items depend on it."""
    owners = {types[i] for i in affected if i not in changed_items}
    return [a for a in called if a in owners]
