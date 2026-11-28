"""Rule R2/R3: breadth-first traversal prerequisite -> dependent, with path records."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from .model import Dataset


@dataclass(frozen=True)
class Reached:
    work_id: str
    hop: int
    path: tuple[str, ...]  # root ... work_id (shortest path found by BFS)


@dataclass(frozen=True)
class Impact:
    root: str
    reached: tuple[Reached, ...]  # BFS order, root first

    @property
    def work_ids(self) -> list[str]:
        return [r.work_id for r in self.reached]


def propagate(ds: Dataset, root: str) -> Impact:
    """Include the root, follow prerequisite->dependent transitively (R2).

    Closed work is traversed too (R3 only stops *notification* of its owner).
    A visited set makes cycles terminate.
    """
    if root not in ds.work_items:
        raise KeyError(root)
    seen = {root}
    out = [Reached(root, 0, (root,))]
    queue = deque(out)
    while queue:
        cur = queue.popleft()
        for nxt in ds.successors.get(cur.work_id, ()):
            if nxt in seen:
                continue
            seen.add(nxt)
            r = Reached(nxt, cur.hop + 1, cur.path + (nxt,))
            out.append(r)
            queue.append(r)
    return Impact(root, tuple(out))


def recipients_of(
    ds: Dataset,
    impact: Impact,
    *,
    exclude_decider: str | None = None,
    add_decider_manager_for: str | None = None,
) -> dict[str, list[Reached]]:
    """R3: distinct owners of OPEN affected items -> the open items that reach them."""
    by_owner: dict[str, list[Reached]] = {}
    for r in impact.reached:
        w = ds.work_items[r.work_id]
        if w.is_open:
            by_owner.setdefault(w.owner_id, []).append(r)
    if exclude_decider and exclude_decider in by_owner:
        by_owner.pop(exclude_decider, None)
    if add_decider_manager_for and add_decider_manager_for in ds.employees:
        mgr = ds.employees[add_decider_manager_for].manager_id
        if mgr and mgr in ds.employees and mgr not in by_owner:
            root_reached = [impact.reached[0]] if impact.reached else []
            by_owner[mgr] = list(root_reached)
    return dict(sorted(by_owner.items()))


def rings(impact: Impact) -> dict[int, list[str]]:
    """Group affected work items by distance from the decision (ring 0 = the item it names)."""
    out: dict[int, list[str]] = {}
    for r in impact.reached:
        out.setdefault(r.hop, []).append(r.work_id)
    return out
