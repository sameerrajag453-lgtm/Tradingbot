"""SQLite persistence: order log, duplicate guard, kill switch, paper accounts."""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from datetime import datetime, timezone


class Database:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.RLock()
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        self._init()

    def _conn(self):
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")  # web process + worker process share the file safely
        return c

    def execute(self, sql: str, params: tuple = ()) -> int:
        with self._lock:
            c = self._conn()
            try:
                cur = c.execute(sql, params)
                c.commit()
                return cur.lastrowid if cur.lastrowid else cur.rowcount
            finally:
                c.close()

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        with self._lock:
            c = self._conn()
            try:
                return [dict(r) for r in c.execute(sql, params).fetchall()]
            finally:
                c.close()

    def _init(self):
        stmts = [
            """CREATE TABLE IF NOT EXISTS orders(
                id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, mode TEXT, exchange TEXT, symbol TEXT,
                action TEXT, side TEXT, order_type TEXT, amount REAL, price REAL, usdt REAL, leverage REAL,
                client_id TEXT, exchange_order_id TEXT, status TEXT, verified INTEGER DEFAULT 0,
                filled REAL DEFAULT 0, avg_price REAL, realized_pnl REAL DEFAULT 0, message TEXT)""",
            "CREATE TABLE IF NOT EXISTS dedupe(key TEXT PRIMARY KEY, ts REAL)",
            "CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT)",
            """CREATE TABLE IF NOT EXISTS scheduled_orders(
                id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, fire_at REAL, mode TEXT, request TEXT,
                summary TEXT, status TEXT, result TEXT)""",
            """CREATE TABLE IF NOT EXISTS trades(
                id INTEGER PRIMARY KEY AUTOINCREMENT, mode TEXT, exchange TEXT, symbol TEXT, side TEXT, qty REAL DEFAULT 0,
                entry_price REAL, exit_price REAL, fees REAL DEFAULT 0, realized_pnl REAL DEFAULT 0, opened_at REAL, closed_at REAL,
                close_reason TEXT, status TEXT, tp REAL, sl REAL, leverage REAL, margin REAL, open_order_id TEXT,
                open_client_id TEXT, closing_since REAL, note TEXT)""",
            """CREATE TABLE IF NOT EXISTS auto_closes(
                id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, mode TEXT, exchange TEXT, symbol TEXT, side TEXT,
                method TEXT, duration_s REAL, fire_at REAL, status TEXT, trade_id INTEGER, claimed_at REAL,
                attempts INTEGER DEFAULT 0, message TEXT, finished_at REAL)""",
            "CREATE TABLE IF NOT EXISTS equity_snapshots(ts REAL, mode TEXT, equity REAL)",
            """CREATE TABLE IF NOT EXISTS paper_account(exchange TEXT PRIMARY KEY, cash REAL)""",
            """CREATE TABLE IF NOT EXISTS paper_positions(exchange TEXT, symbol TEXT, contracts REAL, entry REAL,
                leverage REAL, margin_mode TEXT, PRIMARY KEY(exchange, symbol))""",
            """CREATE TABLE IF NOT EXISTS paper_orders(
                id INTEGER PRIMARY KEY AUTOINCREMENT, exchange TEXT, ts REAL, symbol TEXT, side TEXT, type TEXT,
                amount REAL, price REAL, status TEXT, filled REAL DEFAULT 0, avg REAL, reduce_only INTEGER,
                leverage REAL, margin_mode TEXT, client_id TEXT, trigger_price REAL, trigger_kind TEXT,
                realized REAL DEFAULT 0, fee REAL DEFAULT 0)""",
        ]
        for s in stmts:
            self.execute(s)

    # ---- key/value (kill switch etc.) ----
    def kv_get(self, key: str, default: str | None = None) -> str | None:
        r = self.query("SELECT value FROM kv WHERE key=?", (key,))
        return r[0]["value"] if r else default

    def kv_set(self, key: str, value: str):
        self.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    # ---- duplicate protection ----
    def register_dedupe(self, key: str, window_s: int) -> bool:
        """True if the key is new (order may proceed); False if an identical order was seen within the window."""
        with self._lock:
            now = time.time()
            self.execute("DELETE FROM dedupe WHERE ts < ?", (now - window_s,))
            c = self._conn()
            try:
                cur = c.execute("INSERT OR IGNORE INTO dedupe(key,ts) VALUES(?,?)", (key, now))
                c.commit()
                return cur.rowcount == 1  # rowcount is 0 when the key already existed
            finally:
                c.close()

    # ---- order log ----
    def record_order(self, **f) -> int:
        f.setdefault("ts", time.time())
        cols = ",".join(f)
        return self.execute(f"INSERT INTO orders({cols}) VALUES({','.join('?' * len(f))})", tuple(f.values()))

    def update_order(self, order_id: int, **f):
        sets = ",".join(f"{k}=?" for k in f)
        self.execute(f"UPDATE orders SET {sets} WHERE id=?", (*f.values(), order_id))

    def recent_orders(self, limit: int = 200) -> list[dict]:
        return self.query("SELECT * FROM orders ORDER BY id DESC LIMIT ?", (limit,))

    def realized_today(self, mode: str) -> float:
        start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        r = self.query("SELECT COALESCE(SUM(realized_pnl),0) s FROM orders WHERE ts>=? AND mode=? AND verified=1", (start, mode))
        return float(r[0]["s"])

    # ---- scheduled orders ----
    def add_schedule(self, mode: str, fire_at: float, request_json: str, summary: str) -> int:
        return self.execute("INSERT INTO scheduled_orders(created,fire_at,mode,request,summary,status) VALUES(?,?,?,?,?,'PENDING')",
                            (time.time(), fire_at, mode, request_json, summary))

    def due_schedules(self, horizon: float) -> list[dict]:
        return self.query("SELECT * FROM scheduled_orders WHERE status='PENDING' AND fire_at<=? ORDER BY fire_at", (horizon,))

    def _rowcount(self, sql: str, params: tuple) -> int:
        with self._lock:
            c = self._conn()
            try:
                n = c.execute(sql, params).rowcount
                c.commit()
                return n
            finally:
                c.close()

    def claim_schedule(self, sid: int) -> bool:  # atomic: only one worker can claim a job
        return self._rowcount("UPDATE scheduled_orders SET status='RUNNING' WHERE id=? AND status='PENDING'", (sid,)) == 1

    def cancel_schedule(self, sid: int) -> bool:
        return self._rowcount("UPDATE scheduled_orders SET status='CANCELED' WHERE id=? AND status='PENDING'", (sid,)) == 1

    def finish_schedule(self, sid: int, status: str, result: str):
        self.execute("UPDATE scheduled_orders SET status=?, result=? WHERE id=?", (status, result, sid))

    def list_schedules(self, limit: int = 100) -> list[dict]:
        return self.query("SELECT * FROM scheduled_orders ORDER BY fire_at DESC LIMIT ?", (limit,))

    def reset_paper(self, start_balance: float, exchanges: list[str]):
        for ex in exchanges:
            self.execute("DELETE FROM paper_positions WHERE exchange=?", (ex,))
            self.execute("DELETE FROM paper_orders WHERE exchange=?", (ex,))
            self.execute("INSERT INTO paper_account(exchange,cash) VALUES(?,?) ON CONFLICT(exchange) DO UPDATE SET cash=excluded.cash",
                         (ex, start_balance))

    # ---- trades (history + TP/SL/auto-close bookkeeping) ----
    def add_trade(self, **f) -> int:
        f.setdefault("opened_at", time.time())
        cols = ",".join(f)
        return self.execute(f"INSERT INTO trades({cols}) VALUES({','.join('?' * len(f))})", tuple(f.values()))

    def update_trade(self, tid: int, **f):
        self.execute(f"UPDATE trades SET {','.join(k + '=?' for k in f)} WHERE id=?", (*f.values(), tid))

    def get_trade(self, tid: int):
        r = self.query("SELECT * FROM trades WHERE id=?", (tid,))
        return r[0] if r else None

    def open_trade(self, mode, exchange, symbol, side):
        r = self.query("SELECT * FROM trades WHERE mode=? AND exchange=? AND symbol=? AND side=? AND status='OPEN' ORDER BY id DESC LIMIT 1",
                       (mode, exchange, symbol, side))
        return r[0] if r else None

    def add_or_merge_trade(self, *, mode, exchange, symbol, side, qty, price, fees=0.0, tp=None, sl=None, leverage=None,
                           margin=None, open_order_id=None, open_client_id=None) -> int:
        with self._lock:
            t = self.open_trade(mode, exchange, symbol, side)
            if t:
                nq = t["qty"] + qty
                ne = (t["entry_price"] * t["qty"] + price * qty) / nq if nq else price
                self.update_trade(t["id"], qty=nq, entry_price=ne, fees=(t["fees"] or 0) + fees,
                                  margin=(t["margin"] or 0) + (margin or 0), tp=tp or t["tp"], sl=sl or t["sl"])
                return t["id"]
            return self.add_trade(mode=mode, exchange=exchange, symbol=symbol, side=side, qty=qty, entry_price=price, fees=fees,
                                  tp=tp, sl=sl, leverage=leverage, margin=margin, open_order_id=open_order_id,
                                  open_client_id=open_client_id, status="OPEN")

    def close_trade(self, tid: int, *, exit_price, realized, fees, reason, note=None) -> bool:
        """Closes only if still OPEN (idempotent: first closer wins)."""
        return self._rowcount("UPDATE trades SET status='CLOSED', closed_at=?, exit_price=?, realized_pnl=?, fees=?, close_reason=?, note=COALESCE(?,note) "
                              "WHERE id=? AND status='OPEN'", (time.time(), exit_price, realized, fees, reason, note, tid)) == 1

    def trades(self, mode=None, status=None, limit: int = 1000) -> list[dict]:
        q, p = "SELECT * FROM trades WHERE 1=1", []
        if mode:
            q += " AND mode=?"; p.append(mode)
        if status:
            q += " AND status=?"; p.append(status)
        return self.query(q + " ORDER BY id DESC LIMIT ?", (*p, limit))

    def realized_total(self, mode: str) -> float:
        return float(self.query("SELECT COALESCE(SUM(realized_pnl),0) s FROM trades WHERE mode=? AND status='CLOSED'", (mode,))[0]["s"])

    # ---- scheduled auto-close ----
    ACTIVE_AC = "('WAITING_FILL','ARMED','EXECUTING')"

    def add_auto_close(self, *, mode, exchange, symbol, side, method, duration_s, fire_at, status, trade_id=None, message=""):
        """Atomic: returns the new id, or None when an active schedule already exists for this position."""
        with self._lock:
            c = self._conn()
            try:
                cur = c.execute(
                    "INSERT INTO auto_closes(created,mode,exchange,symbol,side,method,duration_s,fire_at,status,trade_id,message) "
                    "SELECT ?,?,?,?,?,?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM auto_closes WHERE mode=? AND exchange=? AND symbol=? "
                    f"AND side=? AND status IN {self.ACTIVE_AC})",
                    (time.time(), mode, exchange, symbol, side, method, duration_s, fire_at, status, trade_id, message,
                     mode, exchange, symbol, side))
                c.commit()
                return cur.lastrowid if cur.rowcount == 1 else None
            finally:
                c.close()

    def due_auto_closes(self, now: float) -> list[dict]:
        return self.query("SELECT * FROM auto_closes WHERE status='ARMED' AND fire_at<=? ORDER BY fire_at", (now,))

    def claim_auto_close(self, aid: int) -> bool:  # atomic ARMED -> EXECUTING: only one worker/process wins
        return self._rowcount("UPDATE auto_closes SET status='EXECUTING', claimed_at=?, attempts=attempts+1 WHERE id=? AND status='ARMED'",
                              (time.time(), aid)) == 1

    def update_auto_close(self, aid: int, **f):
        if f.get("status") in ("DONE", "DONE_NO_POSITION", "CANCELED", "FAILED", "EXPIRED"):
            f.setdefault("finished_at", time.time())
        self.execute(f"UPDATE auto_closes SET {','.join(k + '=?' for k in f)} WHERE id=?", (*f.values(), aid))

    def auto_closes(self, statuses=None, mode=None, limit: int = 300) -> list[dict]:
        q, p = "SELECT * FROM auto_closes WHERE 1=1", []
        if statuses:
            q += f" AND status IN ({','.join('?' * len(statuses))})"; p += list(statuses)
        if mode:
            q += " AND mode=?"; p.append(mode)
        return self.query(q + " ORDER BY id DESC LIMIT ?", (*p, limit))

    def cancel_auto_closes_for(self, mode, exchange, symbol, side, message: str) -> int:
        return self._rowcount("UPDATE auto_closes SET status='CANCELED', message=?, finished_at=? WHERE mode=? AND exchange=? AND symbol=? "
                              "AND side=? AND status IN ('WAITING_FILL','ARMED')", (message, time.time(), mode, exchange, symbol, side))

    def cancel_auto_close(self, aid: int, message: str = "Cancelled by user") -> bool:
        return self._rowcount("UPDATE auto_closes SET status='CANCELED', message=?, finished_at=? WHERE id=? AND status IN ('WAITING_FILL','ARMED')",
                              (message, time.time(), aid)) == 1

    def active_auto_close(self, mode, exchange, symbol, side):
        r = self.query("SELECT * FROM auto_closes WHERE mode=? AND exchange=? AND symbol=? AND side=? "
                       f"AND status IN {self.ACTIVE_AC} ORDER BY id DESC LIMIT 1", (mode, exchange, symbol, side))
        return r[0] if r else None

    # ---- equity history (charts) ----
    def add_equity(self, mode: str, equity: float):
        self.execute("INSERT INTO equity_snapshots(ts,mode,equity) VALUES(?,?,?)", (time.time(), mode, equity))

    def equity_series(self, mode: str, since: float = 0.0, limit: int = 2000) -> list[dict]:
        return self.query("SELECT ts,equity FROM equity_snapshots WHERE mode=? AND ts>=? ORDER BY ts LIMIT ?", (mode, since, limit))
