"""Pre-trade risk checks. Opening orders are blocked by kill switch, daily loss, size and balance limits."""
from __future__ import annotations

from config import Settings
from database import Database


class RiskError(Exception):
    pass


class RiskManager:
    def __init__(self, settings: Settings, db: Database, mode: str):
        self.s, self.db, self.mode = settings, db, mode

    def lim(self, key: str) -> float:
        """Limit set in the Setup page (stored in DB) overrides the env default."""
        v = self.db.kv_get("limit_" + key)
        return type(getattr(self.s, key))(float(v)) if v is not None else getattr(self.s, key)

    # kill switch persists across restarts
    def kill_switch_active(self) -> bool:
        return self.db.kv_get("kill_switch", "0") == "1"

    def set_kill_switch(self, on: bool):
        self.db.kv_set("kill_switch", "1" if on else "0")

    def validate_open(self, *, usdt, leverage, free_balance, unrealized, order_type, price, ref_price,
                      side, stop_loss=None, take_profit=None):
        if self.kill_switch_active():
            raise RiskError("Kill switch is ACTIVE - new positions are blocked")
        if usdt <= 0:
            raise RiskError("USDT amount must be > 0")
        if usdt > self.lim('max_order_usdt'):
            raise RiskError(f"USDT amount {usdt} exceeds max order size {self.lim('max_order_usdt')}")
        if not 1 <= leverage <= self.lim('max_leverage'):
            raise RiskError(f"Leverage must be between 1 and {self.lim('max_leverage')}")
        if usdt * 1.01 > free_balance:
            raise RiskError(f"Insufficient available USDT: need ~{usdt:.2f}, have {free_balance:.2f}")
        if order_type == "limit" and (not price or price <= 0):
            raise RiskError("Limit order requires a positive price")
        loss = self.db.realized_today(self.mode) + min(unrealized, 0.0)
        if loss <= -self.lim('max_daily_loss_usdt'):
            raise RiskError(f"Max daily loss reached ({loss:.2f} <= -{self.lim('max_daily_loss_usdt')})")
        px = price if order_type == "limit" else ref_price
        if stop_loss:
            if (side == "buy" and stop_loss >= px) or (side == "sell" and stop_loss <= px):
                raise RiskError("Stop loss is on the wrong side of the entry price")
        if take_profit:
            if (side == "buy" and take_profit <= px) or (side == "sell" and take_profit >= px):
                raise RiskError("Take profit is on the wrong side of the entry price")
