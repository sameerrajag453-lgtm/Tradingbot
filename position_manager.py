"""Aggregated view of positions across exchanges."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from exchange_manager import ExchangeManager


class PositionManager:
    def __init__(self, manager: ExchangeManager):
        self.mgr = manager

    def all_positions(self, force: bool = False, exchanges: list[str] | None = None) -> list[dict]:
        snap = self.mgr.snapshot(force=force)
        rows = []
        for ex, d in snap.items():
            if exchanges is None or ex in exchanges:
                rows.extend(d["positions"])
        return rows

    def open_orders(self, force: bool = False, exchanges: list[str] | None = None) -> list[dict]:
        snap = self.mgr.snapshot(force=force)
        return [o for ex, d in snap.items() if exchanges is None or ex in exchanges for o in d.get("orders", [])]

    def close_all(self, executor, exchanges: list[str] | None = None) -> list:
        """Close every open position on the selected exchanges (reduce-only market orders, submitted in parallel
        threads - NOT guaranteed to execute at the same instant)."""
        positions = self.all_positions(force=True, exchanges=exchanges)
        if not positions:
            return []
        with ThreadPoolExecutor(max_workers=min(len(positions), 12)) as pool:
            futs = [pool.submit(executor.close_position, p["exchange"], p["symbol"], p["side"]) for p in positions]
            return [f.result() for f in futs]
