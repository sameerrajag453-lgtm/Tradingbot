"""Scheduled Auto-Close.

* Schedules live in the database (never only in memory / the browser) and survive restarts and redeploys.
* The countdown starts when the entry order is CONFIRMED FILLED, not when the button was clicked.
* A schedule is claimed atomically (ARMED -> EXECUTING) so two threads/processes can never both execute it.
* The close re-reads the real position and closes the actual remaining quantity (reduce-only, never opens the opposite side).
* If an order's result is unknown (timeout / crash) the schedule becomes UNVERIFIED and is reconciled against the real
  position. It is NEVER blindly resubmitted.
"""
from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger(__name__)
EXT_REASON_TOL = 0.002


def validate_cfg(cfg: dict | None, now: float | None = None) -> str | None:
    if not cfg:
        return None
    now = now or time.time()
    if cfg.get("method") == "duration":
        if float(cfg.get("seconds", 0)) < 5:
            return "Auto-close duration must be at least 5 seconds"
    elif cfg.get("method") == "fixed":
        if float(cfg.get("at", 0)) < now + 5:
            return "Auto-close time must be in the future"
    else:
        return "Unknown auto-close method"
    return None


def register(db, *, mode, exchange, symbol, side, cfg, trade_id=None, filled=True, fill_ts=None):
    """Create the persistent schedule. Returns (schedule_id | None, human message)."""
    fill_ts = fill_ts or time.time()
    if cfg["method"] == "duration":
        fire = fill_ts + float(cfg["seconds"]) if filled else None  # countdown starts at the real fill
    else:
        fire = float(cfg["at"])
    status = "ARMED" if filled else "WAITING_FILL"
    sid = db.add_auto_close(mode=mode, exchange=exchange, symbol=symbol, side=side, method=cfg["method"],
                            duration_s=cfg.get("seconds"), fire_at=fire, status=status, trade_id=trade_id,
                            message="Armed at fill" if filled else "Waiting for entry order to fill")
    if sid is None:
        return None, "Auto-close NOT created: this position already has an active schedule"
    return sid, f"Auto-close {status.lower().replace('_', ' ')}"


class AutoCloseService:
    STALE_EXECUTING = 120.0
    RECON_EVERY = 5.0
    SNAPSHOT_EVERY = 60.0

    def __init__(self, db, get_executor, notifier=None, active_modes=None):
        self.db, self.get_executor, self.notifier = db, get_executor, notifier
        self.active_modes = active_modes or (lambda: [])
        self._last_recon = self._last_snap = 0.0

    # ------------------------------------------------------------------ loop
    def tick(self, sync: bool = False):
        now = time.time()
        for ac in self.db.due_auto_closes(now):
            if self.db.claim_auto_close(ac["id"]):
                if sync:
                    self._execute(ac)
                else:
                    threading.Thread(target=self._safe_execute, args=(ac,), daemon=True).start()
        if now - self._last_recon >= self.RECON_EVERY:
            self._last_recon = now
            try:
                self.reconcile()
            except Exception:
                log.exception("auto-close reconcile failed")
        if now - self._last_snap >= self.SNAPSHOT_EVERY:
            self._last_snap = now
            self.snapshot_equity()

    def _safe_execute(self, ac):
        try:
            self._execute(ac)
        except Exception as e:
            log.exception("auto-close execution crashed")
            self._set(ac, "UNVERIFIED", f"Unexpected error - NOT retried automatically: {type(e).__name__}: {e}", alert=True)

    # ------------------------------------------------------------- helpers
    def _alert(self, ac, text):
        if self.notifier and self.notifier.enabled and self.notifier.wants(ac["mode"]):
            self.notifier.send(f"{text}\n{ac['exchange']} - {ac['symbol']} ({ac['side']}) - {ac['mode'].upper()}")

    def _set(self, ac, status, message, alert=False):
        self.db.update_auto_close(ac["id"], status=status, message=message[:400])
        if alert:
            icon = "✅" if status == "DONE" else "⚠️"
            self._alert(ac, f"{icon} SCHEDULED AUTO-CLOSE {status}\n{message[:300]}")

    @staticmethod
    def _find(positions, ac):
        return next((p for p in positions if p["symbol"] == ac["symbol"] and p["side"] == ac["side"]), None)

    # ------------------------------------------------------------ execution
    def _execute(self, ac):
        ex = self.get_executor(ac["mode"])
        try:
            ad = ex.mgr.get_ready_adapter(ac["exchange"])
            pos = self._find(ad.fetch_positions(), ac)
        except Exception as e:  # cannot even see the position: do not submit anything
            self._set(ac, "UNVERIFIED", f"Could not read the position - no order submitted: {e}", alert=True)
            return
        if pos is None:
            self._set(ac, "DONE_NO_POSITION", "Position already closed - nothing to close (no order submitted)")
            return
        res = ex.close_position(ac["exchange"], ac["symbol"], ac["side"], "market", None, reason="SCHEDULED")
        if res.status == "VERIFIED_FILLED":
            try:
                left = self._find(ad.fetch_positions(), ac)
            except Exception:
                self._set(ac, "UNVERIFIED", "Close order filled but the position could not be re-checked", alert=True)
                return
            if left is None:
                self._set(ac, "DONE", f"Closed by schedule - verified on exchange (avg {res.avg_price})", alert=True)
            else:
                self._set(ac, "PARTIAL_REMAINING", f"Close filled but {left['contracts']} still open - check manually", alert=True)
        elif res.status == "PARTIAL":
            self._set(ac, "PARTIAL_REMAINING", res.message, alert=True)
        elif res.status == "SKIPPED":
            self._set(ac, "DONE_NO_POSITION", res.message)
        elif res.status in ("UNVERIFIED", "DUPLICATE"):
            self._set(ac, "UNVERIFIED", res.message + " - will be reconciled, not resubmitted", alert=True)
        else:
            self._set(ac, "FAILED", res.message, alert=True)

    # ---------------------------------------------------------- reconcile
    def _modes_needed(self):
        modes = {t["mode"] for t in self.db.trades(status="OPEN") + self.db.trades(status="PENDING_FILL")}
        modes |= {a["mode"] for a in self.db.auto_closes(["WAITING_FILL", "EXECUTING", "UNVERIFIED", "PARTIAL_REMAINING"])}
        return modes

    def reconcile(self):
        now = time.time()
        for ac in self.db.auto_closes(["EXECUTING"]):
            if now - (ac["claimed_at"] or now) > self.STALE_EXECUTING:
                self._set(ac, "UNVERIFIED", "Process stopped during execution - verify on exchange (not resubmitted)", alert=True)
        for mode in self._modes_needed():
            try:
                ex = self.get_executor(mode)
            except Exception:
                continue
            snap = ex.mgr.snapshot(ttl=4.0)
            self._reconcile_pending_entries(ex, mode)
            self._reconcile_unverified(ex, mode, snap)
            self._reconcile_open_trades(ex, mode, snap)

    def _reconcile_pending_entries(self, ex, mode):
        for t in self.db.trades(mode=mode, status="PENDING_FILL"):
            try:
                ad = ex.mgr.get_ready_adapter(t["exchange"])
                o = ad.fetch_order_verified(t["open_order_id"], t["symbol"], t["open_client_id"])
            except Exception:
                continue
            ac = self.db.active_auto_close(mode, t["exchange"], t["symbol"], t["side"])
            if o and o.get("status") == "closed" and float(o.get("filled") or 0) > 0:
                fill_ts = time.time()
                self.db.update_trade(t["id"], status="OPEN", qty=float(o["filled"]), entry_price=o.get("average") or t["entry_price"],
                                     opened_at=fill_ts)
                if ac and ac["status"] == "WAITING_FILL":
                    fire = fill_ts + float(ac["duration_s"]) if ac["method"] == "duration" else ac["fire_at"]
                    self.db.update_auto_close(ac["id"], status="ARMED", fire_at=fire, message="Entry filled - countdown started at fill")
            elif o and o.get("status") in ("canceled", "cancelled", "expired", "rejected"):
                self.db.update_trade(t["id"], status="CANCELED", closed_at=time.time(), close_reason="ENTRY_CANCELED")
                if ac:
                    self.db.cancel_auto_close(ac["id"], "Entry order was cancelled")
            elif ac and ac["method"] == "fixed" and ac["fire_at"] and ac["fire_at"] < time.time():
                try:  # scheduled time passed before the entry filled: remove the entry order so it cannot fill later
                    ad.cancel_order(t["open_order_id"], t["symbol"])
                except Exception:
                    pass
                self.db.update_trade(t["id"], status="CANCELED", closed_at=time.time(), close_reason="ENTRY_EXPIRED")
                self.db.update_auto_close(ac["id"], status="EXPIRED", message="Close time passed before the entry filled; entry order cancelled")

    def _reconcile_unverified(self, ex, mode, snap):
        for ac in self.db.auto_closes(["UNVERIFIED", "PARTIAL_REMAINING"], mode=mode):
            d = snap.get(ac["exchange"])
            if not d or d.get("error"):
                continue
            pos = self._find(d["positions"], ac)
            if pos is None:
                self.db.update_auto_close(ac["id"], status="DONE", message="Position confirmed closed on the exchange (reconciled)")
                t = self.db.open_trade(mode, ac["exchange"], ac["symbol"], ac["side"])
                if t:
                    self._close_external(ex, t, "SCHEDULED")
                self._alert(ac, "✅ SCHEDULED AUTO-CLOSE confirmed (reconciled)")

    def _reconcile_open_trades(self, ex, mode, snap):
        now = time.time()
        for t in self.db.trades(mode=mode, status="OPEN"):
            d = snap.get(t["exchange"])
            if not d or d.get("error") or not ex.mgr.is_ready(t["exchange"]):
                continue
            if now - (t["opened_at"] or now) < 5 or now - (t["closing_since"] or 0) < 60:
                continue  # just opened, or a close order is in flight
            pos = self._find(d["positions"], t)
            if pos is not None:
                if abs(pos["contracts"] - t["qty"]) > 1e-9 * max(t["qty"], 1):  # partial close / add detected
                    self.db.update_trade(t["id"], qty=pos["contracts"])
                continue
            ac = self.db.active_auto_close(mode, t["exchange"], t["symbol"], t["side"])
            if ac and ac["status"] == "EXECUTING":
                continue
            self._close_external(ex, t, None)

    def _close_external(self, ex, t, reason):
        """Position vanished without the bot closing it (TP/SL on the exchange, liquidation, manual on the exchange)."""
        last = None
        try:
            last = ex.mgr.get_ready_adapter(t["exchange"]).fetch_ticker(t["symbol"])["last"]
        except Exception:
            pass
        sign = 1 if t["side"] == "long" else -1
        if reason is None:
            reason = "EXTERNAL"
            if last:
                tp, sl = t["tp"], t["sl"]
                if tp and ((sign == 1 and last >= tp * (1 - EXT_REASON_TOL)) or (sign == -1 and last <= tp * (1 + EXT_REASON_TOL))):
                    reason = "TP"
                elif sl and ((sign == 1 and last <= sl * (1 + EXT_REASON_TOL)) or (sign == -1 and last >= sl * (1 - EXT_REASON_TOL))):
                    reason = "SL"
        pnl = ((last - t["entry_price"]) * t["qty"] * sign) if last else 0.0
        if self.db.close_trade(t["id"], exit_price=last, realized=(t["realized_pnl"] or 0) + pnl, fees=t["fees"] or 0, reason=reason,
                               note="exit price / PnL estimated from the last price"):
            self.db.cancel_auto_closes_for(t["mode"], t["exchange"], t["symbol"], t["side"], f"Position closed by {reason}")
            try:
                ex._cleanup_protective(ex.mgr.get_ready_adapter(t["exchange"]), t["symbol"])
            except Exception:
                pass

    # ------------------------------------------------------------ snapshots
    def snapshot_equity(self):
        for mode in self.active_modes():
            try:
                snap = self.get_executor(mode).mgr.snapshot(ttl=30.0)
                tot = sum(d["balance"]["total"] for d in snap.values() if d["balance"])
                if tot:
                    self.db.add_equity(mode, tot)
            except Exception:
                continue
