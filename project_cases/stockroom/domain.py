"""Validation helpers and event models for stockroom."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence


class EventError(ValueError):
    """Raised when an event or payload is structurally invalid."""


def _reject_bool(value: Any, name: str) -> None:
    if isinstance(value, bool):
        raise EventError(f"{name} must not be a boolean")


def require_nonempty_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or value == "":
        raise EventError(f"{name} must be a nonempty string")
    return value


def require_int(value: Any, name: str) -> int:
    _reject_bool(value, name)
    if isinstance(value, bool) or not isinstance(value, int):
        raise EventError(f"{name} must be an integer")
    return value


def require_nonnegative_int(value: Any, name: str) -> int:
    n = require_int(value, name)
    if n < 0:
        raise EventError(f"{name} must be nonnegative")
    return n


def require_positive_int(value: Any, name: str) -> int:
    n = require_int(value, name)
    if n <= 0:
        raise EventError(f"{name} must be a positive integer")
    return n


def parse_stock(raw: Any) -> dict[str, int]:
    if not isinstance(raw, dict):
        raise EventError("stock must be an object mapping sku to integer")
    stock: dict[str, int] = {}
    for sku, qty in raw.items():
        key = require_nonempty_str(sku, "sku")
        stock[key] = require_nonnegative_int(qty, f"stock[{key}]")
    return stock


@dataclass(frozen=True, slots=True)
class ReserveEvent:
    id: str
    sku: str
    qty: int
    kind: str = "reserve"


@dataclass(frozen=True, slots=True)
class CancelEvent:
    id: str
    kind: str = "cancel"


@dataclass(frozen=True, slots=True)
class ShipEvent:
    id: str
    kind: str = "ship"


@dataclass(frozen=True, slots=True)
class RestockEvent:
    sku: str
    qty: int
    kind: str = "restock"


Event = ReserveEvent | CancelEvent | ShipEvent | RestockEvent


def parse_event(raw: Any) -> Event:
    if not isinstance(raw, Mapping):
        raise EventError("each event must be an object")
    extra = set(raw.keys()) - {"kind", "id", "sku", "qty"}
    if extra:
        raise EventError(f"unknown event fields: {sorted(extra)}")
    kind = raw.get("kind")
    if not isinstance(kind, str):
        raise EventError("event kind must be a string")
    if kind == "reserve":
        expected = {"kind", "id", "sku", "qty"}
        if set(raw.keys()) != expected:
            raise EventError("reserve requires kind, id, sku, qty")
        return ReserveEvent(
            id=require_nonempty_str(raw.get("id"), "id"),
            sku=require_nonempty_str(raw.get("sku"), "sku"),
            qty=require_positive_int(raw.get("qty"), "qty"),
        )
    if kind == "cancel":
        if set(raw.keys()) != {"kind", "id"}:
            raise EventError("cancel requires kind and id")
        return CancelEvent(id=require_nonempty_str(raw.get("id"), "id"))
    if kind == "ship":
        if set(raw.keys()) != {"kind", "id"}:
            raise EventError("ship requires kind and id")
        return ShipEvent(id=require_nonempty_str(raw.get("id"), "id"))
    if kind == "restock":
        if set(raw.keys()) != {"kind", "sku", "qty"}:
            raise EventError("restock requires kind, sku, qty")
        return RestockEvent(
            sku=require_nonempty_str(raw.get("sku"), "sku"),
            qty=require_positive_int(raw.get("qty"), "qty"),
        )
    raise EventError(f"unknown event kind: {kind}")


def parse_events(raw: Any) -> list[Event]:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise EventError("events must be a list")
    return [parse_event(item) for item in raw]


def parse_work(work: Any) -> tuple[dict[str, int], list[Event]]:
    if not isinstance(work, Mapping):
        raise EventError("work must be an object")
    if set(work.keys()) != {"stock", "events"}:
        raise EventError("work must contain exactly stock and events")
    return parse_stock(work["stock"]), parse_events(work["events"])
