"""Dependency graph: adjacency and cycle detection."""
from __future__ import annotations

from collections import defaultdict, deque
from typing import Iterable

from .domain import Task, Work


def successors(tasks: Iterable[Task]) -> dict[str, list[str]]:
    adj: dict[str, list[str]] = defaultdict(list)
    for t in tasks:
        adj.setdefault(t.id, [])
        for d in t.deps:
            adj[d].append(t.id)
    return {k: v for k, v in adj.items()}


def assert_acyclic(work: Work) -> None:
    """Raise ValueError if the dependency graph contains a cycle.

    Cycles are rejected even when every cyclic task is marked done.
    """
    indeg: dict[str, int] = {t.id: 0 for t in work.tasks}
    adj = successors(work.tasks)
    for t in work.tasks:
        for d in t.deps:
            indeg[t.id] += 1
    q = deque(tid for tid, n in indeg.items() if n == 0)
    seen = 0
    while q:
        u = q.popleft()
        seen += 1
        for v in adj.get(u, ()):
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    if seen != len(work.tasks):
        cyclic = sorted(tid for tid, n in indeg.items() if n > 0)
        raise ValueError(f"cycle detected among tasks: {cyclic}")
