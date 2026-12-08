"""Order execution. An order is only reported successful after the exchange itself confirms it."""
from __future__ import annotations

import hashlib
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from config import EXCHANGES, Settings
from database import Database
from exchange_manager import ExchangeManager
from exchanges.base import AdapterError, OrderRejected, OrderUnknown
from autoclose import register, validate_cfg
from risk_manager import RiskError, RiskManager

OPEN_ACTIONS = ("OPEN_LONG", "OPEN_SHORT")
SUCCESS = ("VERIFIED_FILLED", "VERIFIED_OPEN", "VERIFIED_CANCELED")


@dataclass
class OrderRequest:
    action: str                       # OPEN_LONG | OPEN_SHORT | CLOSE_LONG | CLOSE_SHORT
    symbol: str
    amounts: dict = field(default_factory=dict)   # exchange_id -> USDT margin (independent per exchange)
    exchanges: list = field(default_factory=list)  # used by close actions
    leverage: int = 1
    margin_mode: str = "isolated"
    order_type: str = "market"
    price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    auto_close: dict | None = None    # {'method':'duration','seconds':N} | {'method':'fixed','at':epoch_utc}


@dataclass
class ExecResult:
    exchange: str
    action: str
    status: str
    message: str = ""
    order_id: str | None = None
    filled: float = 0.0
    avg_price: float | None = None
    submitted_at: float = 0.0

    @property
    def ok(self) -> bool:
        return self.status in SUCCESS


class OrderExecutor:
    def __init__(self, manager: ExchangeManager, risk: RiskManager, db: Database, settings: Settings, notifier=None):
        self.mgr, self.risk, self.db, self.s = manager, risk, db, settings
        self.notifier = notifier

    # ---------------- public API ----------------
    def execute(self, req: OrderRequest, fire_at: float | None = None) -> list[ExecResult]:
        pre_rejected: list[ExecResult] = []
        if req.action in OPEN_ACTIONS:
            jobs = []
            try:  # simultaneous orders in one request must not jointly exceed the max-open-positions limit
                snap = self.mgr.snapshot(ttl=0.5)
                room = int(self.risk.lim("max_open_positions")) - sum(len(d["positions"]) for d in snap.values())
            except Exception:
                room = None
            for i, (ex, usdt) in enumerate(req.amounts.items()):
                if room is not None and i >= max(room, 0):
                    pre_rejected.append(self._fail(ex, req.action, "REJECTED_PRE_TRADE",
                                                   f"Max open positions reached ({int(self.risk.lim('max_open_positions'))})"))
                else:
                    jobs.append((self._open_one, ex, req, usdt, fire_at))
        elif req.action in ("CLOSE_LONG", "CLOSE_SHORT"):
            side = "long" if req.action == "CLOSE_LONG" else "short"
            jobs = [(self._close_wrapper, ex, req.symbol, side, fire_at, req.order_type, req.price) for ex in req.exchanges]
        else:
            raise ValueError(f"Unknown action {req.action}")
        if not jobs:
            return pre_rejected
        # Threads are submitted back-to-back but are NOT synchronous; see ExecResult.submitted_at
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            futs = [pool.submit(fn, *args) for fn, *args in jobs]
            results = [f.result() for f in futs] + pre_rejected
        for r in results:
            self._notify(r, req.symbol, req.leverage)
        return results

    def _notify(self, res, symbol, leverage=None):
        if self.notifier:
            try:
                self.notifier.notify_result(self.mgr.mode, res, symbol, leverage)
            except Exception:  # alerts must never break trading
                pass

    def cancel_order(self, exchange: str, symbol: str, order_id: str, fire_at: float | None = None) -> ExecResult:
        """Cancel a pending order and confirm with the exchange that it is really gone."""
        action = "CANCEL_ORDER"
        try:
            ad = self.mgr.get_ready_adapter(exchange)
        except AdapterError as e:
            return self._fail(exchange, action, "FAILED", str(e))
        if not self._dedupe(self.mgr.mode, exchange, action, symbol, order_id):
            return self._fail(exchange, action, "DUPLICATE", "Identical cancel seen within window - blocked")
        row = self.db.record_order(mode=self.mgr.mode, exchange=exchange, symbol=symbol, action=action,
                                   exchange_order_id=order_id, status="SUBMITTING")
        self._wait_until(fire_at)
        submitted = time.time()
        err = None
        try:
            ad.cancel_order(order_id, symbol)
        except AdapterError as e:
            err = str(e)
        status, msg = "UNVERIFIED", "Cancel sent but could not be confirmed - check the exchange"
        for _ in range(4):
            o = ad.fetch_order_verified(order_id, symbol, None)
            if o and o.get("status") in ("canceled", "cancelled", "expired"):
                status, msg = "VERIFIED_CANCELED", "Order cancelled (confirmed by exchange)"
                break
            if o and o.get("status") == "closed":
                status, msg = "ALREADY_FILLED", "Order was already filled - nothing to cancel"
                break
            if o is None:
                try:
                    if order_id not in [x["id"] for x in ad.fetch_open_orders([symbol])]:
                        status, msg = "VERIFIED_CANCELED", "Order is no longer open on the exchange"
                        break
                except AdapterError:
                    pass
            time.sleep(0.5)
        else:
            if err and status == "UNVERIFIED":
                status, msg = "FAILED", err
            elif o and o.get("status") == "open":
                status, msg = "FAILED", "Order is still open after cancel request" + (f" ({err})" if err else "")
        self.db.update_order(row, status=status, verified=int(status == "VERIFIED_CANCELED"), message=msg)
        res = ExecResult(exchange, action, status, msg, order_id, 0.0, None, submitted)
        self._notify(res, symbol)
        self.mgr._cache.clear()
        return res

    @staticmethod
    def _wait_until(t: float | None):
        if not t:
            return
        while (d := t - time.time()) > 0:
            time.sleep(d / 2 if d > 0.01 else 0.001)

    def close_position(self, exchange: str, symbol: str, side: str, order_type: str = "market",
                       price: float | None = None, fire_at: float | None = None, reason: str = "MANUAL") -> ExecResult:
        res = self._close_wrapper(exchange, symbol, side, fire_at, order_type, price, reason)
        self._notify(res, symbol)
        return res

    # ---------------- internals ----------------
    def _fail(self, ex, action, status, msg, row_id=None, **extra) -> ExecResult:
        res = ExecResult(ex, action, status, msg, submitted_at=time.time(), **extra)
        if row_id:
            self.db.update_order(row_id, status=status, message=msg)
        else:
            self.db.record_order(mode=self.mgr.mode, exchange=ex, symbol="-", action=action, status=status, message=msg)
        return res

    def _dedupe(self, *parts) -> bool:
        key = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
        return self.db.register_dedupe(key, self.s.dedupe_window_s)

    def _verify(self, ad, order, symbol, client_id, is_market) -> tuple[str, dict | None, str]:
        """Poll the exchange until the order state is known. Returns (status, order, message)."""
        o = None
        for _ in range(8 if is_market else 3):
            o = ad.fetch_order_verified(order.get("id") if order else None, symbol, client_id)
            if o and (o.get("status") in ("closed", "canceled", "cancelled", "rejected", "expired") or not is_market):
                break
            time.sleep(0.6)
        if not o:
            return "UNVERIFIED", None, "Order submitted but NOT found on the exchange - check the exchange UI before retrying"
        st, filled, amt = o.get("status"), float(o.get("filled") or 0), float(o.get("amount") or 0)
        if st == "closed" and filled > 0:
            if amt and filled < amt * 0.999:
                return "PARTIAL", o, f"Partially filled {filled}/{amt}"
            return "VERIFIED_FILLED", o, "Filled (confirmed by exchange)"
        if st == "open":
            return ("VERIFIED_OPEN", o, "Resting on the order book (confirmed by exchange)") if filled == 0 \
                else ("PARTIAL", o, f"Partially filled {filled}/{amt}, remainder open")
        if filled > 0:
            return "PARTIAL", o, f"Order {st} after filling {filled}"
        return "FAILED", o, f"Exchange reports order {st}, nothing filled"

    def _submit(self, ad, ex, action, symbol, side, amount, order_type, price, reduce_only, leverage, margin_mode, row_id, client_id):
        try:
            order = ad.create_order(symbol, side, amount, order_type, price, reduce_only, client_id, leverage, margin_mode)
        except OrderRejected as e:
            return None, self._fail(ex, action, "FAILED", f"Rejected by exchange: {e}", row_id)
        except OrderUnknown as e:
            order = None  # may exist: look it up via client id
            note = str(e)
        else:
            note = ""
        status, o, msg = self._verify(ad, order, symbol, client_id, order_type == "market")
        if note and status == "UNVERIFIED":
            msg = note + ". " + msg
        return (order, o, status, msg), None

    def _open_one(self, ex: str, req: OrderRequest, usdt: float, fire_at: float | None = None) -> ExecResult:
        action = req.action
        side = "buy" if action == "OPEN_LONG" else "sell"
        try:
            ad = self.mgr.get_ready_adapter(ex)
            ref = ad.fetch_ticker(req.symbol)["last"]
            bal = ad.fetch_balance()
            upnl = sum(p["upnl"] for p in ad.fetch_positions())
            cfg_err = validate_cfg(req.auto_close)
            if cfg_err:
                raise RiskError(cfg_err)
            snap = self.mgr.snapshot(ttl=0.5)
            equity = sum(d["balance"]["total"] for d in snap.values() if d["balance"])
            open_n = sum(len(d["positions"]) for d in snap.values())
            self.risk.validate_open(usdt=usdt, leverage=req.leverage, free_balance=bal["free"], unrealized=upnl,
                                    order_type=req.order_type, price=req.price, ref_price=ref, side=side,
                                    stop_loss=req.stop_loss, take_profit=req.take_profit, equity=equity,
                                    account_equity=bal["total"], open_positions=open_n)
            sizing_px = req.price if req.order_type == "limit" else ref
            amount = ad.compute_amount(req.symbol, usdt, req.leverage, sizing_px)
        except (RiskError, AdapterError) as e:
            return self._fail(ex, action, "REJECTED_PRE_TRADE", str(e))
        except Exception as e:
            return self._fail(ex, action, "FAILED", f"{type(e).__name__}: {e}")

        if not self._dedupe(self.mgr.mode, ex, action, req.symbol, usdt, req.leverage, req.order_type, req.price):
            return self._fail(ex, action, "DUPLICATE", f"Identical order seen within {self.s.dedupe_window_s}s - blocked")

        client_id = "bot" + uuid.uuid4().hex[:20]
        row = self.db.record_order(mode=self.mgr.mode, exchange=ex, symbol=req.symbol, action=action, side=side,
                                   order_type=req.order_type, amount=amount, price=req.price, usdt=usdt,
                                   leverage=req.leverage, client_id=client_id, status="SUBMITTING")
        try:
            ad.set_leverage_margin(req.symbol, req.leverage, req.margin_mode)
            self._wait_until(fire_at)  # everything is prepared; submit exactly at the target second
            submitted = time.time()
            out, err = self._submit(ad, ex, action, req.symbol, side, amount, req.order_type, req.price, False,
                                    req.leverage, req.margin_mode, row, client_id)
        except AdapterError as e:
            return self._fail(ex, action, "FAILED", str(e), row)
        if err:
            return err
        order, o, status, msg = out
        filled = float((o or {}).get("filled") or 0)
        avg = (o or {}).get("average")
        # protective orders only once there is a confirmed filled position
        if filled > 0 and (req.stop_loss or req.take_profit):
            msg += self._protect(ad, req, filled, "sell" if side == "buy" else "buy")
        elif (req.stop_loss or req.take_profit) and filled == 0:
            msg += " | SL/TP NOT placed (no fill yet) - set them after the order fills"
        if status in ("VERIFIED_FILLED", "VERIFIED_OPEN", "PARTIAL"):
            msg += self._register_trade(req, ex, side, usdt, filled, avg or ref, o or order or {}, client_id)
            self.mgr._cache.clear()
        self.db.update_order(row, status=status, verified=int(status in SUCCESS or status == "PARTIAL"),
                             exchange_order_id=(o or order or {}).get("id"), filled=filled, avg_price=avg, message=msg)
        return ExecResult(ex, action, status, msg, (o or order or {}).get("id"), filled, avg, submitted)

    @staticmethod
    def _fee(o) -> float:
        try:
            f = (o.get("fee") or {}).get("cost") or (o.get("info") or {}).get("fee") or 0
            return abs(float(f))
        except Exception:
            return 0.0

    def _register_trade(self, req, ex, side, usdt, filled, price, o, client_id) -> str:
        """Record the trade (history, TP/SL) and arm the auto-close from the REAL fill time."""
        pos_side = "long" if side == "buy" else "short"
        now = time.time()
        if filled > 0:
            tid = self.db.add_or_merge_trade(mode=self.mgr.mode, exchange=ex, symbol=req.symbol, side=pos_side, qty=filled, price=price,
                                             fees=self._fee(o), tp=req.take_profit, sl=req.stop_loss, leverage=req.leverage,
                                             margin=usdt, open_order_id=o.get("id"), open_client_id=client_id)
        else:
            tid = self.db.add_trade(mode=self.mgr.mode, exchange=ex, symbol=req.symbol, side=pos_side, qty=0, entry_price=price,
                                    tp=req.take_profit, sl=req.stop_loss, leverage=req.leverage, margin=usdt,
                                    open_order_id=o.get("id"), open_client_id=client_id, status="PENDING_FILL")
        if not req.auto_close:
            return ""
        ts = o.get("lastTradeTimestamp") or o.get("timestamp")
        fill_ts = ts / 1000 if ts and abs(ts / 1000 - now) < 30 else now
        sid, m = register(self.db, mode=self.mgr.mode, exchange=ex, symbol=req.symbol, side=pos_side, cfg=req.auto_close,
                          trade_id=tid, filled=filled > 0, fill_ts=fill_ts)
        return f" | {m}" + (f" #{sid}" if sid else "")

    def _finalize_close(self, ex, symbol, side, status, filled, avg, realized, fee, reason):
        t = self.db.open_trade(self.mgr.mode, ex, symbol, side)
        if not t or not filled:
            return
        if status == "VERIFIED_FILLED":  # whole position closed
            if self.db.close_trade(t["id"], exit_price=avg, realized=(t["realized_pnl"] or 0) + realized,
                                   fees=(t["fees"] or 0) + fee, reason=reason):
                self.db.cancel_auto_closes_for(self.mgr.mode, ex, symbol, side, f"Position closed ({reason})")
                try:
                    self._cleanup_protective(self.mgr.get_ready_adapter(ex), symbol)
                except Exception:
                    pass
        else:  # partial close: keep the trade open with the remaining quantity
            self.db.update_trade(t["id"], qty=max(t["qty"] - filled, 0), realized_pnl=(t["realized_pnl"] or 0) + realized,
                                 fees=(t["fees"] or 0) + fee, closing_since=None)

    @staticmethod
    def _cleanup_protective(ad, symbol):
        """After a full close, cancel leftover reduce-only TP/SL orders so they cannot linger."""
        try:
            for o in ad.fetch_open_orders([symbol]):
                if o["symbol"] == symbol and o["reduce_only"] and o["trigger"]:
                    ad.cancel_order(o["id"], symbol)
        except Exception:
            pass

    def _protect(self, ad, req, filled, close_side) -> str:
        notes = []
        for kind, px in (("sl", req.stop_loss), ("tp", req.take_profit)):
            if not px:
                continue
            try:
                o = ad.create_trigger_order(req.symbol, close_side, filled, px, kind.lower(), req.leverage, req.margin_mode)
                chk = ad.fetch_order_verified(o.get("id"), req.symbol, None)
                notes.append(f"{kind.upper()} {'confirmed' if chk else 'submitted but UNVERIFIED'}")
            except AdapterError as e:
                notes.append(f"{kind.upper()} FAILED ({e})")
        return " | " + ", ".join(notes)

    def _close_wrapper(self, ex: str, symbol: str, side: str, fire_at: float | None = None,
                       order_type: str = "market", price: float | None = None, reason: str = "MANUAL") -> ExecResult:
        action = "CLOSE_LONG" if side == "long" else "CLOSE_SHORT"
        if order_type == "limit" and not (price and price > 0):
            return self._fail(ex, action, "REJECTED_PRE_TRADE", "Limit close needs a positive price")
        try:
            ad = self.mgr.get_ready_adapter(ex)
            pos = next((p for p in ad.fetch_positions() if p["symbol"] == symbol and p["side"] == side), None)
        except AdapterError as e:
            return self._fail(ex, action, "FAILED", str(e))
        if not pos:
            return self._fail(ex, action, "SKIPPED", f"No open {side} position on {symbol}")
        if not self._dedupe(self.mgr.mode, ex, action, symbol, pos["contracts"], order_type, price):
            return self._fail(ex, action, "DUPLICATE", "Identical close seen within window - blocked")
        order_side = "sell" if side == "long" else "buy"
        client_id = "bot" + uuid.uuid4().hex[:20]
        row = self.db.record_order(mode=self.mgr.mode, exchange=ex, symbol=symbol, action=action, side=order_side,
                                   order_type=order_type, price=price, amount=pos["contracts"], client_id=client_id, status="SUBMITTING")
        t0 = self.db.open_trade(self.mgr.mode, ex, symbol, side)
        if t0:
            self.db.update_trade(t0["id"], closing_since=time.time())
        self._wait_until(fire_at)
        submitted = time.time()
        out, err = self._submit(ad, ex, action, symbol, order_side, pos["contracts"], order_type, price, True,
                                int(pos.get("leverage") or 1), pos.get("margin_mode") or "isolated", row, client_id)
        if err:
            return err
        order, o, status, msg = out
        filled = float((o or {}).get("filled") or 0)
        realized = float(((o or {}).get("info") or {}).get("realized") or 0) if ad.is_paper else \
            (pos["upnl"] * filled / pos["contracts"] if filled else 0.0)  # live: estimate from last known uPnL
        if not ad.is_paper and filled:
            msg += " (realized PnL is an estimate)"
        self.db.update_order(row, status=status, verified=int(status in SUCCESS or status == "PARTIAL"),
                             exchange_order_id=(o or order or {}).get("id"), filled=filled,
                             avg_price=(o or {}).get("average"), realized_pnl=realized, message=msg)
        if status in ("VERIFIED_FILLED", "PARTIAL") and filled:
            self._finalize_close(ex, symbol, side, status, filled, (o or {}).get("average"), realized, self._fee(o or {}), reason)
        self.mgr._cache.clear()
        return ExecResult(ex, action, status, msg, (o or order or {}).get("id"), filled, (o or {}).get("average"), submitted)
