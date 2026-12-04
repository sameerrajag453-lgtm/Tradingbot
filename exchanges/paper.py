"""Paper-trading engine persisted in SQLite. Same interface as real adapters; prices come from price_fn.
Simulated data is ONLY ever used in paper mode."""
from __future__ import annotations

import time

from .base import AdapterError, BaseAdapter, OrderRejected


class PaperAdapter(BaseAdapter):
    is_paper = True

    def __init__(self, exchange_id, db, price_fn, funding_fn=None, symbols=None, start_balance=10_000.0, fee_rate=0.0005):
        self.exchange_id, self.db, self.price_fn, self.funding_fn = exchange_id, db, price_fn, funding_fn
        self.fee_rate, self._symbols = fee_rate, symbols or []
        if not db.query("SELECT 1 FROM paper_account WHERE exchange=?", (exchange_id,)):
            db.execute("INSERT INTO paper_account(exchange,cash) VALUES(?,?)", (exchange_id, start_balance))

    # ---- helpers ----
    def _px(self, symbol) -> float:
        return float(self.price_fn(self.exchange_id, symbol))

    def _cash(self) -> float:
        return self.db.query("SELECT cash FROM paper_account WHERE exchange=?", (self.exchange_id,))[0]["cash"]

    def _set_cash(self, v):
        self.db.execute("UPDATE paper_account SET cash=? WHERE exchange=?", (v, self.exchange_id))

    def _pos_rows(self):
        return self.db.query("SELECT * FROM paper_positions WHERE exchange=?", (self.exchange_id,))

    @staticmethod
    def _liq(entry, lev, side):
        return entry * (1 - 1 / lev + 0.005) if side == "long" else entry * (1 + 1 / lev - 0.005)

    # ---- interface ----
    def test_connection(self):
        return True, "Paper account (simulated)"

    def list_symbols(self):
        return list(self._symbols)

    def fetch_ticker(self, symbol):
        p = self._px(symbol)
        return {"last": p, "mark": p}

    def fetch_funding_rate(self, symbol):
        if not self.funding_fn:
            raise AdapterError("No funding source")
        return self.funding_fn(self.exchange_id, symbol)

    def compute_amount(self, symbol, usdt_margin, leverage, price):
        amt = round(usdt_margin * leverage / price, 6)
        if amt < 0.0001:
            raise AdapterError("Computed amount below paper minimum 0.0001")
        return amt

    def set_leverage_margin(self, symbol, leverage, margin_mode):
        self._lev = (leverage, margin_mode)

    def fetch_positions(self):
        self._process_orders()
        out = []
        for r in self._pos_rows():
            c = r["contracts"]
            mark = self._px(r["symbol"])
            side = "long" if c > 0 else "short"
            out.append({
                "exchange": self.exchange_id, "symbol": r["symbol"], "side": side, "contracts": abs(c),
                "size_base": abs(c), "entry": r["entry"], "mark": mark, "leverage": r["leverage"],
                "upnl": (mark - r["entry"]) * c, "rpnl": None, "liq": self._liq(r["entry"], r["leverage"], side),
                "margin_mode": r["margin_mode"],
            })
        return out

    def fetch_balance(self):
        self._process_orders()
        cash = self._cash()
        pos = self.fetch_positions()
        upnl = sum(p["upnl"] for p in pos)
        used = sum(p["contracts"] * p["entry"] / p["leverage"] for p in pos)
        equity = cash + upnl
        return {"total": equity, "free": max(equity - used, 0.0), "used": used}

    # ---- orders ----
    def create_order(self, symbol, side, amount, order_type="market", price=None, reduce_only=False,
                     client_id=None, leverage=1, margin_mode="isolated"):
        if side not in ("buy", "sell") or amount <= 0:
            raise OrderRejected("Invalid side/amount")
        if order_type == "limit" and not price:
            raise OrderRejected("Limit order needs a price")
        if reduce_only:
            cur = next((r["contracts"] for r in self._pos_rows() if r["symbol"] == symbol), 0)
            if cur == 0 or (cur > 0) == (side == "buy"):
                raise OrderRejected("Reduce-only order would not reduce a position")
            amount = min(amount, abs(cur))
        oid = self.db.execute(
            """INSERT INTO paper_orders(exchange,ts,symbol,side,type,amount,price,status,reduce_only,leverage,margin_mode,client_id)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (self.exchange_id, time.time(), symbol, side, order_type, amount, price, "open", int(reduce_only), leverage, margin_mode, client_id))
        self._process_orders(only=oid)
        return self._order_dict(oid)

    def create_trigger_order(self, symbol, side, amount, trigger_price, kind, leverage=1, margin_mode="isolated"):
        oid = self.db.execute(
            """INSERT INTO paper_orders(exchange,ts,symbol,side,type,amount,status,reduce_only,leverage,margin_mode,trigger_price,trigger_kind)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (self.exchange_id, time.time(), symbol, side, "market", amount, "open", 1, leverage, margin_mode, trigger_price, kind))
        return self._order_dict(oid)

    def fetch_order_verified(self, order_id, symbol, client_id=None):
        self._process_orders()
        rows = self.db.query("SELECT id FROM paper_orders WHERE exchange=? AND (id=? OR client_id=?)",
                             (self.exchange_id, int(order_id) if order_id else -1, client_id))
        return self._order_dict(rows[0]["id"]) if rows else None

    def _order_dict(self, oid):
        r = self.db.query("SELECT * FROM paper_orders WHERE id=?", (oid,))[0]
        return {"id": str(r["id"]), "clientOrderId": r["client_id"], "symbol": r["symbol"], "side": r["side"],
                "amount": r["amount"], "filled": r["filled"], "average": r["avg"], "price": r["price"],
                "status": r["status"], "info": {"realized": r["realized"], "fee": r["fee"], "trigger": r["trigger_kind"]}}

    def _process_orders(self, only=None):
        q = "SELECT * FROM paper_orders WHERE exchange=? AND status='open'" + (" AND id=?" if only else "")
        for o in self.db.query(q, (self.exchange_id, only) if only else (self.exchange_id,)):
            try:
                last = self._px(o["symbol"])
            except Exception:
                continue
            pos = next((r["contracts"] for r in self._pos_rows() if r["symbol"] == o["symbol"]), 0)
            if o["trigger_kind"]:
                if pos == 0 or (pos > 0) == (o["side"] == "buy"):
                    self.db.execute("UPDATE paper_orders SET status='canceled' WHERE id=?", (o["id"],))
                    continue
                long_pos = pos > 0
                hit = (last <= o["trigger_price"]) if (o["trigger_kind"] == "sl") == long_pos else (last >= o["trigger_price"])
                if hit:
                    self._fill(o, last)
            elif o["type"] == "market" or (o["side"] == "buy" and o["price"] >= last) or (o["side"] == "sell" and o["price"] <= last):
                self._fill(o, last)

    def _fill(self, o, price):
        symbol, side, amount = o["symbol"], o["side"], o["amount"]
        signed = amount if side == "buy" else -amount
        row = next((r for r in self._pos_rows() if r["symbol"] == symbol), None)
        pos, entry = (row["contracts"], row["entry"]) if row else (0.0, 0.0)
        if o["reduce_only"]:
            if pos == 0 or (pos > 0) == (signed > 0):
                self.db.execute("UPDATE paper_orders SET status='canceled' WHERE id=?", (o["id"],))
                return
            amount = min(amount, abs(pos))
            signed = amount if side == "buy" else -amount
        lev = o["leverage"] or 1
        if not o["reduce_only"]:  # margin check on opening/increasing
            bal_free = self.fetch_balance_noprocess()
            if bal_free < amount * price / lev * (1 + self.fee_rate):
                self.db.execute("UPDATE paper_orders SET status='rejected' WHERE id=?", (o["id"],))
                return
        new = pos + signed
        realized = 0.0
        if pos != 0 and (pos > 0) != (signed > 0):
            realized = min(abs(pos), abs(signed)) * (price - entry) * (1 if pos > 0 else -1)
        if pos == 0 or (pos > 0) == (signed > 0):
            new_entry = (abs(pos) * entry + amount * price) / abs(new)
        elif abs(signed) > abs(pos):
            new_entry = price
        else:
            new_entry = entry
        fee = amount * price * self.fee_rate
        self._set_cash(self._cash() + realized - fee)
        if abs(new) < 1e-12:
            self.db.execute("DELETE FROM paper_positions WHERE exchange=? AND symbol=?", (self.exchange_id, symbol))
        else:
            self.db.execute(
                """INSERT INTO paper_positions(exchange,symbol,contracts,entry,leverage,margin_mode) VALUES(?,?,?,?,?,?)
                   ON CONFLICT(exchange,symbol) DO UPDATE SET contracts=excluded.contracts, entry=excluded.entry,
                   leverage=excluded.leverage, margin_mode=excluded.margin_mode""",
                (self.exchange_id, symbol, new, new_entry, lev, o["margin_mode"]))
        self.db.execute("UPDATE paper_orders SET status='closed', filled=?, avg=?, realized=?, fee=?, amount=? WHERE id=?",
                        (amount, price, realized, fee, amount, o["id"]))

    def fetch_balance_noprocess(self) -> float:
        cash = self._cash()
        rows = self._pos_rows()
        upnl = sum((self._px(r["symbol"]) - r["entry"]) * r["contracts"] for r in rows)
        used = sum(abs(r["contracts"]) * r["entry"] / r["leverage"] for r in rows)
        return cash + upnl - used
