"""Physical stock and reservation holds."""
from __future__ import annotations

from .domain import CancelEvent, Event, RestockEvent, ReserveEvent, ShipEvent


class Ledger:
    """Mutable warehouse state: on-hand units, active holds, retired ids."""

    def __init__(self, stock: dict[str, int]) -> None:
        self.stock: dict[str, int] = dict(stock)
        self.holds: dict[str, tuple[str, int]] = {}  # id -> (sku, qty)
        self.retired: set[str] = set()
        self.held_by_sku: dict[str, int] = {sku: 0 for sku in self.stock}

    def available(self, sku: str) -> int:
        on_hand = self.stock.get(sku, 0)
        held = self.held_by_sku.get(sku, 0)
        return on_hand - held

    def apply(self, event: Event) -> bool:
        """Apply a well-formed event. Return False on semantic rejection."""
        if isinstance(event, ReserveEvent):
            return self._reserve(event)
        if isinstance(event, CancelEvent):
            return self._cancel(event)
        if isinstance(event, ShipEvent):
            return self._ship(event)
        if isinstance(event, RestockEvent):
            return self._restock(event)
        return False

    def _ensure_sku(self, sku: str) -> None:
        self.stock.setdefault(sku, 0)
        self.held_by_sku.setdefault(sku, 0)

    def _reserve(self, event: ReserveEvent) -> bool:
        if event.id in self.holds or event.id in self.retired:
            return False
        self._ensure_sku(event.sku)
        if self.available(event.sku) < event.qty:
            return False
        self.holds[event.id] = (event.sku, event.qty)
        self.held_by_sku[event.sku] += event.qty
        return True

    def _cancel(self, event: CancelEvent) -> bool:
        hold = self.holds.pop(event.id, None)
        if hold is None:
            return False
        sku, qty = hold
        self.held_by_sku[sku] -= qty
        self.retired.add(event.id)
        return True

    def _ship(self, event: ShipEvent) -> bool:
        hold = self.holds.pop(event.id, None)
        if hold is None:
            return False
        sku, qty = hold
        self.held_by_sku[sku] -= qty
        self.stock[sku] -= qty
        self.retired.add(event.id)
        return True

    def _restock(self, event: RestockEvent) -> bool:
        self._ensure_sku(event.sku)
        self.stock[event.sku] += event.qty
        return True
