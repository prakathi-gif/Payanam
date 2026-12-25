"""Dependency graph: which items are hit when another item changes."""
from collections import deque

from .models import Trip


def affected_items(trip: Trip, changed_ids: list[str]) -> list[str]:
    """Everything that depends, directly or not, on the changed items."""
    children: dict[str, list[str]] = {}
    for item in trip.items:
        for parent in item.depends_on:
            children.setdefault(parent, []).append(item.id)

    seen = set(changed_ids)
    queue = deque(changed_ids)
    found = []
    while queue:
        for child in children.get(queue.popleft(), []):
            if child not in seen:
                seen.add(child)
                found.append(child)
                queue.append(child)
    return found


def in_cycle(trip: Trip) -> list[str]:
    """Items left over when we keep removing items with no open dependency."""
    waiting = {i.id: set(i.depends_on) for i in trip.items}
    while True:
        free = [k for k, deps in waiting.items() if not deps & waiting.keys()]
        if not free:
            return list(waiting)
        for k in free:
            del waiting[k]
