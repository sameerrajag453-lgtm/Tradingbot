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

    def peak_equity(self) -> float:
        return float(self.db.kv_get(f"peak_equity_{self.mode}", "0") or 0)

    def update_peak(self, equity: float):
        if equity > self.peak_equity():
            self.db.kv_set(f"peak_equity_{self.mode}", str(equity))

    def drawdown_pct(self, equity: float) -> float:
        peak = self.peak_equity()
        return max((peak - equity) / peak * 100, 0.0) if peak > 0 else 0.0

    def validate_open(self, *, usdt, leverage, free_balance, unrealized, order_type, price, ref_price,
                      side, stop_loss=None, take_profit=None, equity=None, account_equity=None, open_positions=None):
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
        notional = usdt * leverage
        if notional > self.lim("max_position_notional"):
            raise RiskError(f"Position size {notional:,.0f} USDT exceeds max position size {self.lim('max_position_notional'):,.0f}")
        if open_positions is not None and open_positions >= self.lim("max_open_positions"):
            raise RiskError(f"Max open positions reached ({open_positions}/{int(self.lim('max_open_positions'))})")
        if equity:
            self.update_peak(equity)
            dd = self.drawdown_pct(equity)
            if dd >= self.lim("max_drawdown_pct"):
                raise RiskError(f"Max drawdown reached ({dd:.1f}% >= {self.lim('max_drawdown_pct'):g}%)")
        if account_equity:
            risk_amt = notional * abs(px - stop_loss) / px if stop_loss and px else usdt  # no SL: whole margin is at risk
            cap = account_equity * self.lim("per_trade_risk_pct") / 100
            if risk_amt > cap:
                raise RiskError(f"Trade risk {risk_amt:,.2f} USDT exceeds per-trade limit {cap:,.2f} ({self.lim('per_trade_risk_pct'):g}% of account)")
        if stop_loss:
            if (side == "buy" and stop_loss >= px) or (side == "sell" and stop_loss <= px):
                raise RiskError("Stop loss is on the wrong side of the entry price")
        if take_profit:
            if (side == "buy" and take_profit <= px) or (side == "sell" and take_profit >= px):
                raise RiskError("Take profit is on the wrong side of the entry price")
