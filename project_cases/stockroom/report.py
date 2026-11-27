"""Project ledger state into the public summary shape."""
from __future__ import annotations

from typing import Any

from .ledger import Ledger


def project(ledger: Ledger, rejected: list[int]) -> dict[str, Any]:
    skus = sorted(set(ledger.stock) | set(ledger.held_by_sku))
    stock = {sku: ledger.stock.get(sku, 0) for sku in skus}
    available = {sku: ledger.available(sku) for sku in skus}
    active = sorted(ledger.holds.keys())
    return {
        "stock": stock,
        "available": available,
        "active": active,
        "rejected": list(rejected),
    }
