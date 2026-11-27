"""Public entry point for the stockroom application."""
from __future__ import annotations

from typing import Any

from .domain import parse_work
from .ledger import Ledger
from .report import project


def audited_function(work: Any) -> dict[str, Any]:
    """Apply reservation events to a stock snapshot without mutating *work*."""
    stock, events = parse_work(work)
    ledger = Ledger(stock)
    rejected: list[int] = []
    for index, event in enumerate(events):
        if not ledger.apply(event):
            rejected.append(index)
    return project(ledger, rejected)
