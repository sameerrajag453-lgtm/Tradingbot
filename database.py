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
