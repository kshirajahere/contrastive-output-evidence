"""Public entry point for workflow planning."""
from __future__ import annotations

from typing import Any

from .domain import parse_work
from .graph import assert_acyclic
from .planner import plan


def audited_function(work: Any) -> dict[str, Any]:
    """Validate *work* and return ready tasks, finish times, and makespan.

    Does not mutate the input mapping.
    """
    model = parse_work(work)
    assert_acyclic(model)
    return plan(model)
