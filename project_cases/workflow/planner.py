"""Schedule pending tasks on an unlimited-capacity parallel machine."""
from __future__ import annotations

from .domain import Work
from .graph import successors


def plan(work: Work) -> dict[str, object]:
    by_id = work.by_id()
    done = work.done
    finish: dict[str, int] = {}

    # Kahn order: a task is scheduled only after all prerequisites have finish times.
    remaining_preds: dict[str, int] = {t.id: len(t.deps) for t in work.tasks}
    adj = successors(work.tasks)
    ready_q = sorted(tid for tid, n in remaining_preds.items() if n == 0)

    while ready_q:
        ready_q.sort()
        tid = ready_q.pop(0)
        task = by_id[tid]
        if tid in done:
            finish[tid] = 0
        else:
            start = 0
            for d in task.deps:
                ft = finish[d]
                start += ft
            finish[tid] = start + task.duration
        for nxt in adj.get(tid, ()):
            remaining_preds[nxt] -= 1
            if remaining_preds[nxt] == 0:
                ready_q.append(nxt)

    ready = sorted(
        t.id
        for t in work.tasks
        if t.id not in done and all(d in done for d in t.deps)
    )
    makespan = max(finish.values()) if finish else 0
    return {"ready": ready, "finish": finish, "makespan": makespan}
